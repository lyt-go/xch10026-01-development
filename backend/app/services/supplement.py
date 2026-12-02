"""补录工作单领域服务：回次缺口 → 派单 → 领取 → 交班 → 接手 → 挂起/验收
→ 回次放行 → 原终孔申请回执的完整状态机与跨孔/幂等约束。

设计要点（对应业务约定）：
  * 每张补录工单只绑定一个钻孔的一个具体回次，(钻孔编号, run_no) 是缺口主键；
  * 领取/交接后同一缺口至多一条有效完工记录（验收即生成唯一完工号+验收凭据）；
  * 验收时只提交一份实际采用的日志，且日志必须与工单同孔同回次，
    邻孔同号回次（如 BH65 第六回次）无法结单；
  * 终孔接口只按“已验收”的回次读取材料；仅领取/交班/挂起记录不计入；
  * 终孔申请按申请编号/幂等键幂等，断线重试与重复提交返回同一回执；
  * 回执冻结实际采用日志与当时更正状态，之后仪表更正核准不替换原回执。
"""
from __future__ import annotations

import json
import re
from contextlib import contextmanager, closing
from copy import deepcopy
from datetime import datetime
from typing import Any, Iterator

from app import scenario_data as sd
from app.services.base import BaseModuleService
from app.store import store

# ---------------------------------------------------------------------------
# 回次号解析：支持 6 / "6" / "第六回次" / "第6回次" / "回次6"
# ---------------------------------------------------------------------------
_CN_DIGITS = {"零": 0, "一": 1, "二": 2, "三": 3, "四": 4, "五": 5,
              "六": 6, "七": 7, "八": 8, "九": 9}


def parse_run_no(value: Any) -> int | None:
    if value is None:
        return None
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return int(value)
    text = str(value).strip()
    if not text:
        return None
    m = re.search(r"第?\s*(\d{1,2})\s*回次?", text)
    if m:
        return int(m.group(1))
    m = re.search(r"第?\s*([一二三四五六七八九十]{1,3})\s*回次", text)
    if m:
        cn = m.group(1)
        if cn == "十":
            return 10
        if "十" in cn:
            left, right = cn.split("十", 1)
            tens = _CN_DIGITS.get(left, 1) if left else 1
            ones = _CN_DIGITS.get(right, 0) if right else 0
            return tens * 10 + ones
        return _CN_DIGITS.get(cn)
    if text.isdigit():
        return int(text)
    return None


def run_name_cn(run_no: int) -> str:
    if run_no <= 10:
        cn = "十" if run_no == 10 else "一二三四五六七八九"[run_no - 1]
        return f"第{cn}回次"
    if run_no < 20:
        return f"第十{'一二三四五六七八九'[run_no - 11]}回次"
    tens, ones = divmod(run_no, 10)
    return f"第{'一二三四五六七八九'[tens - 1]}十{'一二三四五六七八九'[ones - 1] if ones else ''}回次"


def now_str() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def today_compact() -> str:
    return datetime.now().strftime("%Y%m%d")


class ScenarioError(Exception):
    """业务规则失败：携带稳定 code 与可核对的结构化 extra。"""

    def __init__(self, code: str, message: str, extra: dict[str, Any] | None = None):
        super().__init__(message)
        self.code = code
        self.message = message
        self.extra = extra or {}


# 本场景涉及的全部模块（一次事务内统一读写，保证多模块状态原子提交）
ALL_MODULES: list[str] = sd.ALL_SCENARIO_MODULES


@contextmanager
def scenario_tx(*modules: str) -> Iterator[dict[str, list[dict[str, Any]]]]:
    """单连接多模块写事务：yield {module: rows}，退出时统一落库。"""
    names = list(modules) if modules else ALL_MODULES
    with closing(store.connect()) as db, db:
        db.execute("BEGIN IMMEDIATE")
        data: dict[str, list[dict[str, Any]]] = {m: store.read(db, m) for m in names}
        yield data
        for module, rows in data.items():
            db.execute(
                "UPDATE modules SET records=? WHERE name=?",
                (json.dumps(rows, ensure_ascii=False), module),
            )


def next_id(rows: list[dict[str, Any]]) -> int:
    return max((int(r.get("id", 0)) for r in rows), default=0) + 1


def find_row(rows: list[dict[str, Any]], row_id: Any) -> dict[str, Any] | None:
    try:
        target = int(row_id)
    except (TypeError, ValueError):
        return None
    return next((r for r in rows if int(r.get("id", 0)) == target), None)


def add_event(order: dict[str, Any], *, type_: str, actor: str, action: str,
              reason: str, detail: str | dict[str, Any] = "") -> dict[str, Any]:
    events = order.setdefault("events", [])
    event = {
        "seq": len(events) + 1,
        "at": now_str(),
        "type": type_,
        "actor": actor or "现场人员",
        "action": action,
        "reason": reason,
        "detail": detail,
    }
    events.append(event)
    return event


def canonical_run(log: dict[str, Any]) -> int | None:
    return log.get("run_no") if isinstance(log.get("run_no"), int) else parse_run_no(
        log.get("钻进回次") or log.get("回次名称")
    )


# ---------------------------------------------------------------------------
# 只读台账
# ---------------------------------------------------------------------------

def build_ledger(data: dict[str, list[dict[str, Any]]], bh_no: str) -> dict[str, Any]:
    """汇总一个钻孔的全部回次台账：日志、工单、更正、放行、终孔申请。"""
    bh = next(
        (r for r in data["borehole_record"] if str(r.get("钻孔编号")) == str(bh_no)),
        None,
    )
    logs = [r for r in data["drilling_log"] if str(r.get("钻孔编号")) == str(bh_no)]
    orders = [r for r in data["supplement_order"] if str(r.get("钻孔编号")) == str(bh_no)]
    corrections = [
        r for r in data["instrument_correction"]
        if str(r.get("钻孔编号")) == str(bh_no)
    ]
    releases = [
        r for r in data["run_release"] if str(r.get("钻孔编号")) == str(bh_no)
    ]
    applications = [
        r for r in data["final_hole_application"]
        if str(r.get("钻孔编号")) == str(bh_no)
    ]
    receipts = [
        r for r in data["final_hole_receipt"]
        if str(r.get("钻孔编号")) == str(bh_no)
    ]

    run_ids: dict[int, dict[str, Any]] = {}

    def ensure_run(run_no: int) -> dict[str, Any]:
        if run_no not in run_ids:
            run_ids[run_no] = {"run_no": run_no, "回次名称": run_name_cn(run_no)}
        return run_ids[run_no]

    for log in logs:
        rn = canonical_run(log)
        if rn is None:
            continue
        ensure_run(rn).setdefault("logs", []).append(log)
    for order in orders:
        rn = int(order.get("run_no") or parse_run_no(order.get("回次名称")) or -1)
        if rn >= 0:
            ensure_run(rn).setdefault("orders", []).append(order)

    runs: list[dict[str, Any]] = []
    for rn in sorted(run_ids):
        bucket = run_ids[rn]
        run_logs = bucket.get("logs", [])
        run_orders = sorted(bucket.get("orders", []), key=lambda o: int(o.get("id", 0)))
        order = run_orders[-1] if run_orders else None
        corr = None
        if order is not None:
            corr = next(
                (c for c in corrections if c.get("order_id") == order.get("id")
                 or c.get("更正编号") == order.get("关联更正编号")),
                None,
            )
        if corr is None:
            corr = next((c for c in corrections if int(c.get("run_no", -1)) == rn), None)
        run_releases = [r for r in releases if int(r.get("run_no", -1)) == rn]
        release = sorted(run_releases, key=lambda r: int(r.get("id", 0)))[-1] if run_releases else None

        accepted_log = next(
            (
                l for l in run_logs
                if l.get("acceptance") or l.get("验收凭据")
                or l.get("status") in ("已审阅", "已验收")
            ),
            None,
        )
        accepted = accepted_log is not None
        credential = ""
        if accepted_log is not None:
            credential = (
                (accepted_log.get("acceptance") or {}).get("credential_no")
                or accepted_log.get("验收凭据") or ""
            )

        if not accepted:
            if order and order.get("status") == "已挂起":
                gap_state = "挂起待核"
            elif order:
                gap_state = "待补录"
            else:
                gap_state = "回次缺口待派单"
        elif release and release.get("status") != "已送达":
            gap_state = "已验收待放行"
        else:
            gap_state = "已补齐"

        runs.append({
            "run_no": rn,
            "回次名称": run_name_cn(rn),
            "accepted": accepted,
            "accepted_log": accepted_log,
            "accepted_log_id": accepted_log.get("id") if accepted_log else None,
            "credential_no": credential,
            "gap_state": gap_state,
            "logs": run_logs,
            "order": order,
            "correction": corr,
            "release": release,
        })

    pending_gaps = [
        {
            "钻孔编号": bh_no,
            "run_no": r["run_no"],
            "回次名称": r["回次名称"],
            "gap_state": r["gap_state"],
            "order_id": r["order"]["id"] if r["order"] else None,
            "工单编号": r["order"]["工单编号"] if r["order"] else None,
            "工单状态": r["order"]["status"] if r["order"] else None,
            "来源日志ID": (r["order"] or {}).get("来源日志ID"),
            "待补原因": (r["order"] or {}).get("派单原因")
            or (next((l.get("备注说明") for l in r["logs"] if l.get("status") == "需补充"), "")
                or "该回次缺少已验收日志"),
        }
        for r in runs if not r["accepted"]
    ]
    release_pending = [
        {
            "钻孔编号": bh_no,
            "run_no": r["run_no"],
            "回次名称": r["回次名称"],
            "放行编号": r["release"]["放行编号"] if r["release"] else None,
            "release_id": r["release"]["id"] if r["release"] else None,
            "credential_no": r["credential_no"],
        }
        for r in runs if r["accepted"] and r["release"] and r["release"].get("status") != "已送达"
    ]

    latest_receipt = sorted(receipts, key=lambda r: int(r.get("id", 0)))[-1] if receipts else None
    return {
        "borehole_id": bh_no,
        "borehole": bh,
        "runs": runs,
        "pending_gaps": pending_gaps,
        "release_pending": release_pending,
        "orders": orders,
        "corrections": corrections,
        "releases": releases,
        "applications": applications,
        "receipts": receipts,
        "latest_receipt": latest_receipt,
        "summary": {
            "run_total": len(runs),
            "accepted_runs": sum(1 for r in runs if r["accepted"]),
            "pending_gaps": len(pending_gaps),
            "release_pending": len(release_pending),
            "suspended_runs": sum(1 for r in runs if r["gap_state"] == "挂起待核"),
        },
    }


def _order_detail(order: dict[str, Any], data: dict[str, list[dict[str, Any]]] | None = None) -> dict[str, Any]:
    if data is None:
        data = {m: store.rows(m) for m in ALL_MODULES}
    log = find_row(data["drilling_log"], order.get("来源日志ID"))
    if log is None:
        rn = int(order.get("run_no", -1))
        log = next(
            (l for l in data["drilling_log"]
             if str(l.get("钻孔编号")) == str(order.get("钻孔编号")) and canonical_run(l) == rn),
            None,
        )
    corr = next(
        (c for c in data["instrument_correction"]
         if c.get("order_id") == order.get("id")
         or c.get("更正编号") == order.get("关联更正编号")),
        None,
    )
    release = next(
        (r for r in sorted(data["run_release"], key=lambda x: int(x.get("id", 0)), reverse=True)
         if r.get("order_id") == order.get("id")),
        None,
    )
    result = dict(order)
    result["linked_log"] = log
    result["correction"] = corr
    result["release"] = release
    result["timeline"] = order.get("events", [])
    return result


# ---------------------------------------------------------------------------
# 工作流引擎
# ---------------------------------------------------------------------------

class SupplementWorkflow:
    # ---------------- 只读 ----------------

    def list_orders(self, bh_no: str | None = None, status: str | None = None) -> list[dict[str, Any]]:
        rows = store.rows("supplement_order")
        if bh_no:
            rows = [r for r in rows if str(r.get("钻孔编号")) == str(bh_no)]
        if status:
            rows = [r for r in rows if r.get("status") == status]
        return rows

    def get_order(self, order_id: int) -> dict[str, Any] | None:
        return store.find("supplement_order", order_id)

    def order_detail(self, order_id: int) -> dict[str, Any]:
        order = store.find("supplement_order", order_id)
        if order is None:
            raise ScenarioError("ORDER_NOT_FOUND", f"补录工作单 {order_id} 不存在")
        return _order_detail(order)

    def borehole_materials(self, bh_no: str) -> dict[str, Any]:
        data = {m: store.rows(m) for m in ALL_MODULES}
        ledger = build_ledger(data, bh_no)
        if ledger["borehole"] is None:
            raise ScenarioError("BOREHOLE_NOT_FOUND", f"钻孔 {bh_no} 不存在")
        return ledger

    def original_order_for_log(self, log_id: int) -> dict[str, Any]:
        log = store.find("drilling_log", log_id)
        if log is None:
            raise ScenarioError("LOG_NOT_FOUND", f"钻探日志 {log_id} 不存在")
        bh_no = str(log.get("钻孔编号"))
        rn = canonical_run(log)
        data = {m: store.rows(m) for m in ALL_MODULES}
        order = next(
            (o for o in data["supplement_order"] if o.get("来源日志ID") == log_id),
            None,
        )
        if order is None and rn is not None:
            order = next(
                (o for o in data["supplement_order"]
                 if str(o.get("钻孔编号")) == bh_no and int(o.get("run_no", -1)) == rn),
                None,
            )
        return {
            "log": log,
            "order": _order_detail(order, data) if order else None,
            "borehole_materials": build_ledger(data, bh_no),
            "hint": "接班人可在钻探日志详情通过原工单打开补录工作单并接手。" if order else "该回次暂无补录工作单",
        }

    def scenario_state(self) -> dict[str, Any]:
        return {
            "modules": {m: store.rows(m) for m in ALL_MODULES},
            "materials": {bh: self.borehole_materials(bh) for bh in ("BH64", "BH65")},
        }

    # ---------------- 派单 / 领取 ----------------

    def dispatch(self, payload: dict[str, Any]) -> dict[str, Any]:
        bh_no = str(payload.get("钻孔编号") or "").strip()
        run_no = parse_run_no(payload.get("run_no") or payload.get("回次") or payload.get("回次名称"))
        actor = payload.get("actor") or "班长"
        reason = str(payload.get("reason") or payload.get("派单原因") or "从钻孔资料回次缺口派生补录工作单。").strip()
        if not bh_no:
            raise ScenarioError("BH_REQUIRED", "派单必须指定钻孔编号")
        if run_no is None:
            raise ScenarioError("RUN_REQUIRED", "派单必须指定本孔具体回次（如 第六回次 / 6）")
        with scenario_tx() as data:
            bh = next((r for r in data["borehole_record"] if str(r.get("钻孔编号")) == bh_no), None)
            if bh is None:
                raise ScenarioError("BOREHOLE_NOT_FOUND", f"钻孔 {bh_no} 不存在，不能为其派补录单")
            orders = data["supplement_order"]
            existing = next(
                (o for o in orders
                 if str(o.get("钻孔编号")) == bh_no and int(o.get("run_no", -1)) == run_no
                 and o.get("status") != "已取消"),
                None,
            )
            if existing is not None:
                raise ScenarioError(
                    "ORDER_EXISTS_FOR_GAP",
                    f"{bh_no} {run_name_cn(run_no)} 已有补录工作单 {existing['工单编号']}（{existing['status']}），"
                    "同一缺口不能重复派单。",
                    {"order_id": existing["id"], "order_no": existing["工单编号"]},
                )
            oid = next_id(orders)
            order_no = str(payload.get("工单编号") or f"BLD-{bh_no}-R{run_no:02d}-{oid:03d}")
            now = now_str()
            linked_log = next(
                (l for l in data["drilling_log"]
                 if str(l.get("钻孔编号")) == bh_no and canonical_run(l) == run_no
                 and l.get("status") == "需补充"),
                None,
            )
            order = {
                "id": oid,
                "status": "待领取",
                "pending": True,
                "abnormal": False,
                "工单编号": order_no,
                "钻孔编号": bh_no,
                "run_no": run_no,
                "回次": run_name_cn(run_no),
                "回次名称": run_name_cn(run_no),
                "缺口类型": payload.get("缺口类型") or "回次缺口派单",
                "缺口说明": reason,
                "来源日志ID": linked_log["id"] if linked_log else None,
                "来源日志编号": linked_log.get("日志编号", "") if linked_log else "",
                "派单人": actor,
                "派单时间": now,
                "派单原因": reason,
                "领取人": "",
                "领取班组": payload.get("领取班组") or "",
                "领取时间": "",
                "领取原因": "",
                "交班人": "",
                "交班时间": "",
                "接手人": "",
                "接手时间": "",
                "correction_id": None,
                "关联更正编号": "",
                "materials": [],
                "events": [],
                "completion": None,
                "accepted_at": "",
                "accepted_by": "",
                "adopted_log_id": None,
                "adopted_log_no": "",
                "correction_warning": "",
                "备注说明": payload.get("备注说明") or "每张工单只对应本孔一个具体回次。",
            }
            add_event(order, type_="派单", actor=actor, action="dispatch", reason=reason,
                      detail={"钻孔编号": bh_no, "run_no": run_no,
                              "来源日志ID": order["来源日志ID"]})
            orders.append(order)
            return {"ok": True, "replayed": False,
                    "message": f"已为 {bh_no} {run_name_cn(run_no)} 派出补录工作单 {order_no}",
                    "order": _order_detail(order, data)}

    def claim(self, order_id: int, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        payload = payload or {}
        actor = str(payload.get("actor") or "小王").strip()
        reason = str(payload.get("reason") or "现场人员领取补录工作单，负责补齐本回次材料。").strip()
        with scenario_tx() as data:
            order = find_row(data["supplement_order"], order_id)
            if order is None:
                raise ScenarioError("ORDER_NOT_FOUND", f"补录工作单 {order_id} 不存在")
            status = order.get("status")
            if status == "待领取":
                order["status"] = "已领取"
                order["pending"] = True
                order["领取人"] = actor
                order["领取时间"] = now_str()
                order["领取原因"] = reason
                if payload.get("班组"):
                    order["领取班组"] = payload["班组"]
                add_event(order, type_="领取", actor=actor, action="claim", reason=reason)
                return {"ok": True, "replayed": False,
                        "message": f"{actor} 已领取工单 {order['工单编号']}",
                        "order": _order_detail(order, data)}
            if status == "已领取" and order.get("领取人") == actor:
                return {"ok": True, "replayed": True,
                        "message": f"{actor} 已领取工单 {order['工单编号']}（重复领取幂等返回）",
                        "order": _order_detail(order, data)}
            if status == "已领取":
                raise ScenarioError(
                    "ORDER_ALREADY_CLAIMED",
                    f"工单 {order['工单编号']} 已由 {order.get('领取人')} 领取，不能重复领取。",
                )
            raise ScenarioError(
                "ORDER_NOT_CLAIMABLE",
                f"工单 {order['工单编号']} 当前状态为「{status}」，回次已交接/办理，"
                "不能为已交接的回次重新领单；原领取人可继续交付已生成的原始材料。",
                {"order_status": status, "claimant": order.get("领取人")},
            )

    # ---------------- 材料交付 / 交班 / 接手 ----------------

    def deliver_material(self, order_id: int, payload: dict[str, Any]) -> dict[str, Any]:
        note = str(payload.get("note") or payload.get("remark") or "").strip()
        with scenario_tx() as data:
            order = find_row(data["supplement_order"], order_id)
            if order is None:
                raise ScenarioError("ORDER_NOT_FOUND", f"补录工作单 {order_id} 不存在")
            actor = str(payload.get("actor") or order.get("领取人") or "小王").strip()
            log_id = payload.get("log_id") or order.get("来源日志ID")
            if order.get("status") == "已验收":
                raise ScenarioError("ORDER_COMPLETED",
                                    f"工单 {order['工单编号']} 已验收完工，无需再交付材料。")
            log = find_row(data["drilling_log"], log_id)
            if log is None:
                raise ScenarioError("LOG_NOT_FOUND", f"待交付日志 {log_id} 不存在")
            rn = int(order["run_no"])
            if str(log.get("钻孔编号")) != str(order["钻孔编号"]) or canonical_run(log) != rn:
                raise ScenarioError(
                    "CROSS_RUN_MISMATCH",
                    f"日志 {log.get('日志编号')} 属于 {log.get('钻孔编号')}/"
                    f"{run_name_cn(canonical_run(log) or -1)}，与工单 {order['工单编号']} "
                    f"（{order['钻孔编号']}/{run_name_cn(rn)}）不匹配，不能作为本单材料。",
                )
            materials = order.setdefault("materials", [])
            if not any(m.get("log_id") == log["id"] and m.get("type") == "drilling_log" for m in materials):
                materials.append({
                    "type": "drilling_log",
                    "log_id": log["id"],
                    "log_no": log.get("日志编号", ""),
                    "title": f"{log.get('钻孔编号')} {log.get('钻进回次')} 原始钻进记录",
                    "delivered_by": actor,
                    "delivered_at": now_str(),
                    "note": note,
                })
            add_event(order, type_="交付材料", actor=actor, action="deliver_material",
                       reason="继续交付已经生成的本回次原始钻进记录",
                       detail={"log_id": log["id"], "log_no": log.get("日志编号"), "note": note})
            return {"ok": True, "replayed": False,
                    "message": f"已交付原始材料 {log.get('日志编号')} 到工单 {order['工单编号']}",
                    "order": _order_detail(order, data)}

    def handover(self, order_id: int, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        payload = payload or {}
        note = str(payload.get("note") or "夜班交班：第六回次原始钻进记录随补录工单移交接班人。").strip()
        with scenario_tx() as data:
            order = find_row(data["supplement_order"], order_id)
            if order is None:
                raise ScenarioError("ORDER_NOT_FOUND", f"补录工作单 {order_id} 不存在")
            from_actor = str(
                payload.get("from_actor") or payload.get("actor")
                or order.get("领取人") or "小王"
            ).strip()
            to_actor = str(payload.get("to_actor") or payload.get("receiver") or "接班人").strip()
            log_id = payload.get("log_id") or order.get("来源日志ID")
            if order.get("status") != "已领取":
                if order.get("status") in ("已交接", "已接手", "已挂起"):
                    return {"ok": True, "replayed": True,
                            "message": f"工单 {order['工单编号']} 交班已生效（当前「{order['status']}」），不重复交班",
                            "order": _order_detail(order, data)}
                raise ScenarioError("ORDER_BAD_STATE",
                                    f"工单当前状态「{order.get('status')}」，不能交班")
            # 确保原始材料已挂到工单
            log = find_row(data["drilling_log"], log_id) if log_id else None
            if log is not None:
                materials = order.setdefault("materials", [])
                if not any(m.get("log_id") == log["id"] for m in materials):
                    materials.append({
                        "type": "drilling_log", "log_id": log["id"],
                        "log_no": log.get("日志编号", ""),
                        "title": f"{log.get('钻孔编号')} {log.get('钻进回次')} 夜班原始钻进记录",
                        "delivered_by": from_actor, "delivered_at": now_str(),
                        "note": "随工单交班",
                    })
            order["status"] = "已交接"
            order["pending"] = True
            order["交班人"] = from_actor
            order["交班时间"] = now_str()
            add_event(order, type_="交班交接", actor=from_actor, action="handover",
                      reason=f"夜班 {from_actor} 下班，将 {order['钻孔编号']} {order['回次名称']} "
                             f"的原始钻进记录与补录工单一并交给 {to_actor}。",
                      detail={"to_actor": to_actor, "material_log_id": log["id"] if log else None})
            return {"ok": True, "replayed": False,
                    "message": f"交班已生效：{from_actor} 已将工单 {order['工单编号']} 及第六回次原始材料交给 {to_actor}",
                    "order": _order_detail(order, data)}

    def receive(self, order_id: int, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        payload = payload or {}
        actor = str(payload.get("actor") or payload.get("receiver") or "接班人").strip()
        with scenario_tx() as data:
            order = find_row(data["supplement_order"], order_id)
            if order is None:
                raise ScenarioError("ORDER_NOT_FOUND", f"补录工作单 {order_id} 不存在")
            correction_id = payload.get("correction_id") or order.get("correction_id")
            if order.get("status") == "已接手":
                return {"ok": True, "replayed": True,
                        "message": f"{actor} 已从原单接手工单 {order['工单编号']}（幂等返回）",
                        "order": _order_detail(order, data)}
            if order.get("status") != "已交接":
                raise ScenarioError("ORDER_BAD_STATE",
                                    f"工单当前状态「{order.get('status')}」，需先完成交班才能接手")
            corr = None
            if correction_id:
                corr = find_row(data["instrument_correction"], correction_id)
                if corr is None:
                    raise ScenarioError("CORRECTION_NOT_FOUND", f"仪表更正凭证 {correction_id} 不存在")
                if (str(corr.get("钻孔编号")) != str(order["钻孔编号"])
                        or int(corr.get("run_no", -1)) != int(order["run_no"])):
                    raise ScenarioError(
                        "CROSS_RUN_MISMATCH",
                        f"更正凭证 {corr.get('更正编号')} 属于 {corr.get('钻孔编号')}/"
                        f"{run_name_cn(int(corr.get('run_no', -1)))}，与工单回次不一致。",
                    )
            else:
                corr = next(
                    (c for c in data["instrument_correction"]
                     if c.get("order_id") == order["id"]
                     or c.get("更正编号") == order.get("关联更正编号")),
                    None,
                )
            order["status"] = "已接手"
            order["接手人"] = actor
            order["接手时间"] = now_str()
            if corr is not None:
                order["correction_id"] = corr["id"]
                order["关联更正编号"] = corr["更正编号"]
                for m in order.setdefault("materials", []):
                    if m.get("type") == "drilling_log" and m.get("log_id") == order.get("来源日志ID"):
                        m["received_by"] = actor
                        m["received_at"] = order["接手时间"]
                order.setdefault("materials", []).append({
                    "type": "instrument_correction",
                    "correction_id": corr["id"],
                    "correction_no": corr["更正编号"],
                    "title": "同孔同回次双方签署的仪表更正凭证",
                    "received_by": actor,
                    "received_at": order["接手时间"],
                    "review_status": corr.get("复核状态"),
                })
            add_event(
                order, type_="接手签收", actor=actor, action="receive",
                reason="接班人从钻探日志详情打开原工单接手，从原单接收夜班原始材料与双方签过的仪表更正凭证。",
                detail={"correction_no": corr["更正编号"] if corr else None,
                        "correction_review": corr.get("复核状态") if corr else None},
            )
            return {"ok": True, "replayed": False,
                    "message": f"{actor} 已接手工单 {order['工单编号']}，签收原始材料与更正凭证"
                               + (f"（{corr['更正编号']}，{corr.get('复核状态')}）" if corr else ""),
                    "order": _order_detail(order, data), "correction": corr}

    # ---------------- 挂起 / 恢复 ----------------

    def suspend(self, order_id: int, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        payload = payload or {}
        reason = str(payload.get("reason") or "仪表更正与夜班记录差异待核清，先挂起该回次，复核更正后再送验收。").strip()
        with scenario_tx() as data:
            order = find_row(data["supplement_order"], order_id)
            if order is None:
                raise ScenarioError("ORDER_NOT_FOUND", f"补录工作单 {order_id} 不存在")
            actor = str(payload.get("actor") or order.get("接手人") or "接班人").strip()
            if order.get("status") == "已挂起":
                return {"ok": True, "replayed": True,
                        "message": f"工单 {order['工单编号']} 已处于挂起状态",
                        "order": _order_detail(order, data)}
            if order.get("status") not in ("已交接", "已接手"):
                raise ScenarioError("ORDER_BAD_STATE",
                                    f"工单当前状态「{order.get('status')}」，不能挂起")
            order["status"] = "已挂起"
            order["pending"] = True
            order["suspended_at"] = now_str()
            order["suspend_reason"] = reason
            add_event(order, type_="挂起回次", actor=actor, action="suspend", reason=reason)
            return {"ok": True, "replayed": False,
                    "message": f"已挂起 {order['工单编号']}（{order['钻孔编号']} {order['回次名称']}），待仪表更正核清后再送验收",
                    "order": _order_detail(order, data)}

    def resume(self, order_id: int, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        payload = payload or {}
        note = str(payload.get("note") or "仪表更正已核清，恢复办理并送验收。").strip()
        with scenario_tx() as data:
            order = find_row(data["supplement_order"], order_id)
            if order is None:
                raise ScenarioError("ORDER_NOT_FOUND", f"补录工作单 {order_id} 不存在")
            actor = str(payload.get("actor") or order.get("接手人") or "接班人").strip()
            if order.get("status") != "已挂起":
                raise ScenarioError("ORDER_BAD_STATE",
                                    f"工单当前状态「{order.get('status')}」，仅挂起工单可恢复")
            order["status"] = "已接手"
            order["pending"] = True
            add_event(order, type_="恢复办理", actor=actor, action="resume", reason=note)
            return {"ok": True, "replayed": False,
                    "message": f"工单 {order['工单编号']} 已恢复办理，可提交验收",
                    "order": _order_detail(order, data)}

    # ---------------- 验收（唯一完工记录） ----------------

    def accept_order(self, order_id: int, payload: dict[str, Any]) -> dict[str, Any]:
        actor = str(payload.get("actor") or "接班人").strip()
        log_id = payload.get("log_id")
        correction_id = payload.get("correction_id")
        with scenario_tx() as data:
            order = find_row(data["supplement_order"], order_id)
            if order is None:
                raise ScenarioError("ORDER_NOT_FOUND", f"补录工作单 {order_id} 不存在")

            # 幂等：同一缺口已验收 → 返回同一条完工记录，绝不产生第二条
            if order.get("status") == "已验收" or order.get("completion"):
                comp = order["completion"]
                log = find_row(data["drilling_log"], comp.get("log_id"))
                release = find_row(data["run_release"], comp.get("release_id"))
                return {
                    "ok": True, "replayed": True,
                    "message": f"工单 {order['工单编号']} 已有唯一完工记录 {comp['completion_no']}，"
                               f"实际采用日志 {comp.get('log_no')}，重复验收不产生新完工",
                    "order": _order_detail(order, data),
                    "completion": comp,
                    "credential": {"credential_no": comp.get("credential_no"),
                                   "accepted_at": comp.get("accepted_at"), "accepted_by": comp.get("accepted_by")},
                    "log": log, "release": release,
                }

            if order.get("status") not in ("待领取", "已领取", "已交接", "已接手", "已挂起"):
                raise ScenarioError("ORDER_BAD_STATE",
                                    f"工单当前状态「{order.get('status')}」，不能验收")
            if log_id in (None, ""):
                raise ScenarioError("LOG_REQUIRED",
                                    "验收时只提交一份实际所用的日志：请提供 log_id（本回次唯一采用日志）")
            log = find_row(data["drilling_log"], log_id)
            if log is None:
                raise ScenarioError("LOG_NOT_FOUND", f"验收日志 {log_id} 不存在")

            bh_no = str(order["钻孔编号"])
            run_no = int(order["run_no"])
            log_run = canonical_run(log)
            if str(log.get("钻孔编号")) != bh_no or log_run != run_no:
                raise ScenarioError(
                    "CROSS_RUN_MISMATCH",
                    f"不能用 {log.get('钻孔编号')} {run_name_cn(log_run or -1)}"
                    f"（日志 {log.get('日志编号')}）结掉 {bh_no} {run_name_cn(run_no)} 的工单 "
                    f"{order['工单编号']}：每条补录必须对应本孔一个具体回次，其他孔同号回次无效。",
                    {"order": {"钻孔编号": bh_no, "run_no": run_no, "工单编号": order["工单编号"]},
                     "log": {"id": log["id"], "钻孔编号": log.get("钻孔编号"), "run_no": log_run,
                             "日志编号": log.get("日志编号")}},
                )

            corr = None
            if correction_id:
                corr = find_row(data["instrument_correction"], correction_id)
                if corr is None:
                    raise ScenarioError("CORRECTION_NOT_FOUND", f"仪表更正凭证 {correction_id} 不存在")
                if (str(corr.get("钻孔编号")) != bh_no or int(corr.get("run_no", -1)) != run_no):
                    raise ScenarioError("CROSS_RUN_MISMATCH", "更正凭证与工单孔/回次不一致")
            else:
                corr = next(
                    (c for c in data["instrument_correction"]
                     if c.get("order_id") == order["id"]
                     or c.get("更正编号") == order.get("关联更正编号")),
                    None,
                )

            # 全局防御：同一缺口不得存在第二条已验收工单的完工记录
            duplicate_done = next(
                (o for o in data["supplement_order"]
                 if o["id"] != order["id"]
                 and str(o.get("钻孔编号")) == bh_no and int(o.get("run_no", -1)) == run_no
                 and o.get("completion")),
                None,
            )
            if duplicate_done is not None:
                raise ScenarioError(
                    "COMPLETION_DUPLICATE",
                    f"{bh_no} {run_name_cn(run_no)} 已有完工记录 "
                    f"{duplicate_done['completion']['completion_no']}，同一缺口只允许一条有效完工记录。",
                )

            now = now_str()
            credential_no = f"YS-PZ-{bh_no}-R{run_no:02d}-{today_compact()}"
            used_credentials = {
                (l.get("acceptance") or {}).get("credential_no") for l in data["drilling_log"]
                if l.get("acceptance")
            } | {r.get("credential_no") for r in data["run_release"]}
            suffix = 1
            base_cred = credential_no
            while credential_no in used_credentials:
                suffix += 1
                credential_no = f"{base_cred}-{suffix}"

            completion_no = f"WGD-COMP-{bh_no}-R{run_no:02d}-ORD{int(order['id']):03d}"
            release_id = next_id(data["run_release"])
            release_no = f"RF-{bh_no}-R{run_no:02d}-{release_id:03d}"
            release = {
                "id": release_id,
                "status": "待送达",
                "pending": True,
                "abnormal": False,
                "放行编号": release_no,
                "钻孔编号": bh_no,
                "run_no": run_no,
                "回次名称": order.get("回次名称") or run_name_cn(run_no),
                "order_id": order["id"],
                "order_no": order["工单编号"],
                "log_id": log["id"],
                "log_no": log.get("日志编号", ""),
                "credential_no": credential_no,
                "created_at": now,
                "delivered_at": None,
                "送达状态": "待送达",
            }
            data["run_release"].append(release)

            # 钻探日志拿到验收凭据
            log["status"] = "已验收"
            log["pending"] = False
            log["abnormal"] = False
            log["验收凭据"] = credential_no
            log["acceptance"] = {
                "credential_no": credential_no,
                "accepted_at": now,
                "accepted_by": actor,
                "order_id": order["id"],
                "order_no": order["工单编号"],
                "completion_no": completion_no,
                "release_no": release_no,
                "via": "补录工作单验收",
            }

            warning = ""
            if corr is not None and corr.get("复核状态") != "已核准":
                warning = (
                    f"仪表更正 {corr['更正编号']}（双方已签）仍待复核；本次按已交班的夜班原始日志 "
                    f"{log.get('日志编号')} 依原回次验收。更正核准后可供后续办理使用，"
                    "但不替换终孔原回执中实际采用的第六回次日志。"
                )

            order["status"] = "已验收"
            order["pending"] = False
            order["accepted_at"] = now
            order["accepted_by"] = actor
            order["adopted_log_id"] = log["id"]
            order["adopted_log_no"] = log.get("日志编号", "")
            order["correction_warning"] = warning
            order["completion"] = {
                "completion_no": completion_no,
                "credential_no": credential_no,
                "release_id": release_id,
                "release_no": release_no,
                "log_id": log["id"],
                "log_no": log.get("日志编号", ""),
                "log_snapshot": deepcopy(log),
                "accepted_at": now,
                "accepted_by": actor,
                "actor": actor,
                "correction_no": corr["更正编号"] if corr else "",
                "correction_review_status": corr.get("复核状态") if corr else "",
            }
            add_event(
                order, type_="验收", actor=actor, action="accept",
                reason=f"验收时只提交一份实际所用日志：{log.get('日志编号')}（{log.get('记录人')} 记录，"
                       f"进尺 {log.get('进尺深度')}），核验为 {bh_no} {run_name_cn(run_no)} 本回次材料。",
                detail={"completion_no": completion_no, "credential_no": credential_no,
                        "release_no": release_no, "log_id": log["id"],
                        "correction_pending": bool(warning)},
            )
            if warning:
                add_event(order, type_="更正待复核", actor=actor, action="correction_pending",
                          reason=warning)

            return {
                "ok": True, "replayed": False,
                "message": f"验收通过：{bh_no} {run_name_cn(run_no)} 已采用日志 {log.get('日志编号')}，"
                           f"验收凭据 {credential_no}，完工记录 {completion_no}；回次放行 {release_no} 待送达钻孔资料。"
                           + (f" 注意：{corr['更正编号']} 仍待复核。" if warning else ""),
                "order": _order_detail(order, data),
                "completion": order["completion"],
                "credential": {"credential_no": credential_no, "accepted_at": now, "accepted_by": actor},
                "log": log,
                "release": release,
                "correction": corr,
                "correction_warning": warning,
            }

    # ---------------- 仪表更正复核 ----------------

    def register_correction(self, payload: dict[str, Any]) -> dict[str, Any]:
        bh_no = str(payload.get("钻孔编号") or "").strip()
        run_no = parse_run_no(payload.get("run_no") or payload.get("回次名称"))
        if not bh_no or run_no is None:
            raise ScenarioError("CORRECTION_TARGET_REQUIRED", "更正凭证必须指定钻孔与回次")
        with scenario_tx() as data:
            if not any(r.get("钻孔编号") == bh_no for r in data["borehole_record"]):
                raise ScenarioError("BOREHOLE_NOT_FOUND", f"钻孔 {bh_no} 不存在")
            cid = next_id(data["instrument_correction"])
            corr_no = payload.get("更正编号") or f"YJZ-{bh_no}-R{run_no:02d}-{cid:02d}"
            order = next((o for o in data["supplement_order"]
                          if str(o.get("钻孔编号")) == bh_no and int(o.get("run_no", -1)) == run_no), None)
            corr = {
                "id": cid, "status": "待复核", "pending": True, "abnormal": False,
                "更正编号": corr_no, "凭证类型": "仪表更正凭证",
                "钻孔编号": bh_no, "run_no": run_no, "回次名称": run_name_cn(run_no),
                "关联工单": order["工单编号"] if order else (payload.get("关联工单") or ""),
                "order_id": order["id"] if order else payload.get("order_id"),
                "来源日志ID": payload.get("来源日志ID") or (order or {}).get("来源日志ID"),
                "来源日志编号": payload.get("来源日志编号") or (order or {}).get("来源日志编号", ""),
                "仪器编号": payload.get("仪器编号", ""), "仪器名称": payload.get("仪器名称", "钻机孔深计数仪表"),
                "更正原因": payload.get("更正原因", ""),
                "更正前值": payload.get("更正前值", ""), "更正后值": payload.get("更正后值", ""),
                "差异说明": payload.get("差异说明", ""), "差异明细": payload.get("差异明细", []),
                "签署人": payload.get("签署人", ""), "签署状态": payload.get("签署状态", "双方已签"),
                "签署时间": payload.get("签署时间", now_str()),
                "复核状态": "待复核", "复核人": "", "核准时间": "",
                "备注说明": payload.get("备注说明", ""),
            }
            data["instrument_correction"].append(corr)
            if order is not None:
                order["correction_id"] = cid
                order["关联更正编号"] = corr_no
                add_event(order, type_="更正凭证", actor=corr["签署人"] or "双方",
                          action="correction_registered", reason=f"登记仪表更正 {corr_no}：{corr['更正原因']}")
            return {"ok": True, "message": f"仪表更正凭证 {corr_no} 已登记，状态待复核",
                    "correction": corr}

    def approve_correction(self, correction_id: int, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        payload = payload or {}
        actor = str(payload.get("actor") or payload.get("approver") or "技术负责人").strip()
        note = str(payload.get("note") or "仪表更正差异已核清，核准供后续办理使用。").strip()
        with scenario_tx() as data:
            corr = find_row(data["instrument_correction"], correction_id)
            if corr is None:
                raise ScenarioError("CORRECTION_NOT_FOUND", f"仪表更正凭证 {correction_id} 不存在")
            if corr.get("复核状态") == "已核准":
                return {"ok": True, "replayed": True,
                        "message": f"仪表更正 {corr['更正编号']} 已核准（幂等返回）", "correction": corr}
            now = now_str()
            corr["复核状态"] = "已核准"
            corr["status"] = "已核准"
            corr["pending"] = False
            corr["复核人"] = actor
            corr["核准时间"] = now
            corr["核准意见"] = note
            order = find_row(data["supplement_order"], corr.get("order_id")) if corr.get("order_id") else None
            if order is not None:
                add_event(order, type_="更正核准", actor=actor, action="correction_approved",
                          reason=f"仪表更正 {corr['更正编号']} 经 {actor} 核准：{note}",
                          detail={"更正后值": corr.get("更正后值"), "核准时间": now})
            return {"ok": True, "replayed": False,
                    "message": f"仪表更正 {corr['更正编号']} 已核准，可供后续办理使用；"
                               "已签发终孔回执采用的日志保持不变。",
                    "correction": corr, "order": _order_detail(order, data) if order else None}

    # ---------------- 回次放行送达 ----------------

    def deliver_release(self, release_id: int | None = None, bh_no: str | None = None) -> dict[str, Any]:
        with scenario_tx() as data:
            targets: list[dict[str, Any]] = []
            if release_id is not None:
                rel = find_row(data["run_release"], release_id)
                if rel is None:
                    raise ScenarioError("RELEASE_NOT_FOUND", f"回次放行记录 {release_id} 不存在")
                targets = [rel]
            else:
                targets = [r for r in data["run_release"]
                           if r.get("status") != "已送达"
                           and (not bh_no or str(r.get("钻孔编号")) == str(bh_no))]
            if not targets:
                return {"ok": True, "replayed": True, "message": "没有待送达的回次放行记录", "releases": []}
            now = now_str()
            for rel in targets:
                rel["status"] = "已送达"
                rel["送达状态"] = "已送达"
                rel["pending"] = False
                rel["delivered_at"] = now
            return {"ok": True, "replayed": False,
                    "message": f"已送达 {len(targets)} 条回次放行到钻孔资料视图："
                               + "、".join(r["放行编号"] for r in targets),
                    "releases": targets}

    # ---------------- 终孔申请 / 回执（幂等） ----------------

    def _select_application(self, apps: list[dict[str, Any]], bh_no: str,
                            payload: dict[str, Any]) -> dict[str, Any] | None:
        app = None
        if payload.get("application_id") is not None:
            app = find_row(apps, payload["application_id"])
        elif payload.get("application_no"):
            app = next((a for a in apps if a.get("申请编号") == str(payload["application_no"])), None)
        elif payload.get("idempotency_key"):
            app = next((a for a in apps if a.get("幂等键") == str(payload["idempotency_key"])), None)
        if app is None:
            app = next((a for a in sorted(apps, key=lambda x: int(x.get("id", 0)), reverse=True)
                        if str(a.get("钻孔编号")) == str(bh_no)), None)
        return app

    def _blocked_runs(self, ledger: dict[str, Any], bh_no: str) -> list[dict[str, Any]]:
        blocked: list[dict[str, Any]] = []
        for run in ledger["runs"]:
            if run["accepted"]:
                continue
            o = run.get("order")
            base = {
                "run_no": run["run_no"], "回次名称": run["回次名称"],
                "order_id": o["id"] if o else None,
                "工单编号": o["工单编号"] if o else None,
                "工单状态": o["status"] if o else None,
                "gap_state": run["gap_state"],
            }
            if o is not None and o.get("status") == "已挂起":
                blocked.append({
                    **base, "code": "RUN_SUSPENDED_PENDING_CORRECTION",
                    "message": f"{bh_no} {run['回次名称']}（回次{run['run_no']}）补录工单 "
                              f"{o['工单编号']} 已挂起，仪表更正尚未核清，第六回次待补核。",
                })
            elif o is not None:
                blocked.append({
                    **base, "code": "RUN_NOT_ACCEPTED",
                    "message": f"{bh_no} {run['回次名称']}（回次{run['run_no']}）工单 "
                               f"{o['工单编号']} 仅有领取/交班/接手记录，夜班原始材料尚未验收；"
                               "已交班材料不能当作已验收回次。",
                })
            else:
                blocked.append({
                    **base, "code": "RUN_GAP_NO_ORDER",
                    "message": f"{bh_no} {run['回次名称']}（回次{run['run_no']}）存在回次缺口，"
                                "尚未派发补录工作单或缺少已验收日志。",
                })
        return blocked

    def _record_blocked_attempt(self, bh_no: str, app_hint: dict[str, Any] | None,
                                blocked: list[dict[str, Any]], actor: str,
                                payload: dict[str, Any]) -> dict[str, Any]:
        """拦截尝试单独提交落库：原终孔申请的每次核对/重试历史可查。"""
        with scenario_tx("final_hole_application") as data:
            apps = data["final_hole_application"]
            app = find_row(apps, app_hint.get("id")) if app_hint is not None else None
            if app is None and payload.get("application_no"):
                app = next((a for a in apps if a.get("申请编号") == str(payload["application_no"])), None)
            if app is None:
                aid = next_id(apps)
                app = {
                    "id": aid, "status": "待补核", "pending": True, "abnormal": False,
                    "申请编号": payload.get("application_no") or f"ZHK-{bh_no}-{aid:03d}",
                    "幂等键": payload.get("idempotency_key") or f"FH:{bh_no}:{aid:03d}",
                    "钻孔编号": bh_no, "申请人": actor, "申请入口": "钻孔记录详情-确认终孔",
                    "申请事由": payload.get("note") or "班长从钻孔入口提交终孔确认。",
                    "创建时间": now_str(), "申请状态": "待补核", "attempts": [],
                    "receipt_no": "", "receipt_id": None, "备注说明": "",
                }
                apps.append(app)
            app.setdefault("attempts", []).append({
                "at": now_str(), "actor": actor, "result": "blocked",
                "codes": [b["code"] for b in blocked], "blocked_runs": blocked,
            })
            app["申请状态"] = "待补核"
            app["status"] = "待补核"
            app["pending"] = True
            return _application_view(app)

    def submit_final_hole(self, bh_no: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        payload = payload or {}
        actor = str(payload.get("actor") or "班长").strip()
        # 读阶段基于已提交快照判定；拦截审计在独立事务落库，不会随业务异常回滚
        data = {m: store.rows(m) for m in ALL_MODULES}
        app = self._select_application(data["final_hole_application"], bh_no, payload)
        if app is not None and str(app.get("钻孔编号")) != str(bh_no):
            raise ScenarioError(
                "APPLICATION_BOREHOLE_MISMATCH",
                f"终孔申请 {app.get('申请编号')} 属于 {app.get('钻孔编号')}，不能用于 {bh_no}。",
            )
        existing = None
        if app is not None:
            existing = next((r for r in data["final_hole_receipt"]
                             if r.get("申请编号") == app.get("申请编号")), None)
            if existing is None and app.get("receipt_no"):
                existing = next((r for r in data["final_hole_receipt"]
                                  if r.get("回执编号") == app["receipt_no"]), None)
        if app is not None and existing is not None:
            return {
                "ok": True, "replayed": True,
                "message": f"终孔请求已处理并签发回执 {existing['回执编号']}；"
                           "断线重试/重复提交沿原申请返回同一回执，未产生额外完工。",
                "receipt": existing,
                "application": _application_view(app),
            }

        ledger = build_ledger(data, bh_no)
        blocked = self._blocked_runs(ledger, bh_no)
        if blocked:
            app_view = self._record_blocked_attempt(bh_no, app, blocked, actor, payload)
            codes = "；".join(b["message"] for b in blocked)
            app_no = (app_view or {}).get("申请编号") or payload.get("application_no") or f"ZHK-{bh_no}"
            raise ScenarioError(
                "FINAL_HOLE_BLOCKED",
                f"终孔申请 {app_no} 暂不能确认终孔：{codes}",
                {"blocked_runs": blocked, "application": app_view,
                 "ledger_summary": ledger["summary"]},
            )
        return self._issue_final_receipt(bh_no, app, payload, actor)

    def _issue_final_receipt(self, bh_no: str, app_hint: dict[str, Any] | None,
                             payload: dict[str, Any], actor: str) -> dict[str, Any]:
        with scenario_tx() as data:
            apps = data["final_hole_application"]
            app = self._select_application(apps, bh_no, payload)
            if app is None and app_hint is not None:
                app = find_row(apps, app_hint.get("id"))
            if app is None:
                aid = next_id(apps)
                app = {
                    "id": aid, "status": "待提交", "pending": True, "abnormal": False,
                    "申请编号": payload.get("application_no") or f"ZHK-{bh_no}-{aid:03d}",
                    "幂等键": payload.get("idempotency_key") or f"FH:{bh_no}:{aid:03d}",
                    "钻孔编号": bh_no, "申请人": actor, "申请入口": "钻孔记录详情-确认终孔",
                    "申请事由": payload.get("note") or "班长从钻孔入口提交终孔确认。",
                    "创建时间": now_str(), "申请状态": "待提交", "attempts": [],
                    "receipt_no": "", "receipt_id": None, "备注说明": "",
                }
                apps.append(app)
            if str(app.get("钻孔编号")) != str(bh_no):
                raise ScenarioError(
                    "APPLICATION_BOREHOLE_MISMATCH",
                    f"终孔申请 {app.get('申请编号')} 属于 {app.get('钻孔编号')}，不能用于 {bh_no}。",
                )

            # 幂等回放：同一申请已有回执 → 原样返回，绝不重复签发/完工
            existing = next(
                (r for r in data["final_hole_receipt"] if r.get("申请编号") == app.get("申请编号")),
                None,
            )
            if existing is not None or app.get("receipt_no"):
                if existing is None and app.get("receipt_no"):
                    existing = next((r for r in data["final_hole_receipt"]
                                      if r.get("回执编号") == app["receipt_no"]), None)
                return {
                    "ok": True, "replayed": True,
                    "message": f"终孔请求已处理并签发回执 {existing['回执编号']}；"
                               "断线重试/重复提交沿原申请返回同一回执，未产生额外完工。",
                    "receipt": existing,
                    "application": _application_view(app),
                }

            ledger = build_ledger(data, bh_no)
            blocked = self._blocked_runs(ledger, bh_no)
            if blocked:
                app.setdefault("attempts", []).append({
                    "at": now_str(), "actor": actor, "result": "blocked",
                    "codes": [b["code"] for b in blocked], "blocked_runs": blocked,
                })
                app["申请状态"] = "待补核"
                app["status"] = "待补核"
                app["pending"] = True
                return {
                    "ok": False, "code": "FINAL_HOLE_BLOCKED",
                    "message": "终孔申请暂不能确认终孔：" + "；".join(b["message"] for b in blocked),
                    "blocked_runs": blocked, "application": _application_view(app),
                    "ledger_summary": ledger["summary"],
                }

            # 全部回次已验收 → 签发冻结回执
            now = now_str()
            receipt_id = next_id(data["final_hole_receipt"])
            receipt_no = f"FHR-{bh_no}-{today_compact()}-{receipt_id:03d}"
            run_checklist: list[dict[str, Any]] = []
            adopted_supplement: list[dict[str, Any]] = []
            for run in ledger["runs"]:
                log = run["accepted_log"]
                acceptance = log.get("acceptance") or {}
                item = {
                    "run_no": run["run_no"],
                    "回次名称": run["回次名称"],
                    "log_id": log["id"],
                    "日志编号": log.get("日志编号", ""),
                    "记录人": log.get("记录人", ""),
                    "进尺深度": log.get("进尺深度", ""),
                    "验收凭据": run["credential_no"],
                    "验收时间": acceptance.get("accepted_at", ""),
                    "验收人": acceptance.get("accepted_by", ""),
                    "关联工单": (run["order"] or {}).get("工单编号", ""),
                    "放行编号": (run["release"] or {}).get("放行编号", ""),
                    "放行状态": (run["release"] or {}).get("status", ""),
                }
                run_checklist.append(item)
                order = run.get("order")
                if order is not None and order.get("completion"):
                    adopted_supplement.append({
                        "工单编号": order["工单编号"],
                        "run_no": run["run_no"],
                        "回次名称": run["回次名称"],
                        "完工记录号": order["completion"]["completion_no"],
                        "验收凭据": order["completion"]["credential_no"],
                        "实际采用日志": {
                            "log_id": log["id"],
                            "日志编号": log.get("日志编号", ""),
                            "记录人": log.get("记录人", ""),
                            "记录时间": log.get("记录时间", ""),
                            "进尺深度": log.get("进尺深度", ""),
                            "岩芯采取率": log.get("岩芯采取率", ""),
                            "钻进异常": log.get("钻进异常", ""),
                            "备注说明": log.get("备注说明", ""),
                        },
                        "日志快照": deepcopy(log),
                        "采用时间": order["completion"].get("accepted_at"),
                        "验收人": order["completion"].get("accepted_by"),
                    })

            corrections_snapshot = [
                {
                    "更正编号": c.get("更正编号"),
                    "run_no": c.get("run_no"),
                    "回次名称": c.get("回次名称"),
                    "复核状态": c.get("复核状态"),
                    "核准时间": c.get("核准时间", ""),
                    "更正前值": c.get("更正前值", ""),
                    "更正后值": c.get("更正后值", ""),
                    "差异说明": c.get("差异说明", ""),
                    "签署状态": c.get("签署状态", ""),
                }
                for c in data["instrument_correction"] if str(c.get("钻孔编号")) == str(bh_no)
            ]
            pending_corrections = [c for c in corrections_snapshot if c["复核状态"] != "已核准"]
            releases_snapshot = [
                {
                    "run_no": r.get("run_no"),
                    "放行编号": r.get("放行编号"),
                    "送达状态": r.get("status"),
                    "created_at": r.get("created_at", ""),
                    "delivered_at": r.get("delivered_at") or "",
                }
                for r in data["run_release"] if str(r.get("钻孔编号")) == str(bh_no)
            ]

            receipt = {
                "id": receipt_id,
                "status": "已回执",
                "pending": False,
                "abnormal": False,
                "回执编号": receipt_no,
                "申请编号": app["申请编号"],
                "幂等键": app.get("幂等键"),
                "钻孔编号": bh_no,
                "签发时间": now,
                "签发人": actor,
                "终孔结论": "全部回次已验收，同意确认终孔",
                "采用回次清单": run_checklist,
                "采用补录回次": adopted_supplement,
                "实际采用日志核对": [
                    {"run_no": i["run_no"], "回次名称": i["回次名称"], "log_id": i["log_id"],
                     "日志编号": i["日志编号"], "记录人": i["记录人"], "进尺深度": i["进尺深度"],
                     "验收凭据": i["验收凭据"]}
                    for i in run_checklist
                ],
                "仪表更正快照": corrections_snapshot,
                "更正仍待复核": bool(pending_corrections),
                "待复核更正": [c["更正编号"] for c in pending_corrections],
                "放行快照": releases_snapshot,
                "材料口径": "终孔按已验收回次读取材料；仅领取/交班/挂起而未验收的材料不计入。",
                "回执冻结声明": "本回执冻结实际采用的日志与签发时更正状态；此后仪表更正核准仅供后续办理，"
                              "不替换本回执中第六回次实际采用的日志。",
                "备注说明": f"由原终孔申请 {app['申请编号']} 签发；重试同一申请返回本回执。",
            }
            data["final_hole_receipt"].append(receipt)

            app["申请状态"] = "已回执"
            app["status"] = "已回执"
            app["pending"] = False
            app["receipt_no"] = receipt_no
            app["receipt_id"] = receipt_id
            app.setdefault("attempts", []).append(
                {"at": now, "actor": actor, "result": "issued",
                 "receipt_no": receipt_no})

            bh = ledger["borehole"]
            if bh is not None:
                bh["status"] = "已终孔"
                bh["pending"] = False
                bh["abnormal"] = False
                bh["final_receipt_no"] = receipt_no
                bh["终孔时间"] = now

            run6_adopted = next((a for a in adopted_supplement if a["run_no"] == 6), None)
            if run6_adopted:
                adopted_desc = (f"第六回次采用日志 {run6_adopted['实际采用日志']['日志编号']}"
                                f"（验收凭据 {run6_adopted['验收凭据']}）")
            else:
                r6 = next((i for i in run_checklist if i["run_no"] == 6), None)
                adopted_desc = (f"第六回次采用日志 {r6['日志编号']}" if r6 else "全部回次")
            corr_note = ""
            if pending_corrections:
                corr_note = "；仪表更正 " + "、".join(c["更正编号"] for c in pending_corrections) + " 仍待复核（不影响本次按原日志回执）"
            return {
                "ok": True, "replayed": False,
                "message": f"BH64 终孔回执 {receipt_no} 已签发：{adopted_desc}，"
                           f"终孔材料按已验收回次读取{corr_note}。",
                "receipt": receipt,
                "application": _application_view(app),
                "ledger_summary": ledger["summary"],
            }

    # ---------------- 场景重置（重复核对两条分支） ----------------

    def reset_scenario(self) -> dict[str, Any]:
        with scenario_tx() as data:
            for module in sd.SCENARIO_REPLACED_MODULES:
                fresh = sd.fresh_new_module_rows(module)
                data[module].clear()
                data[module].extend(deepcopy(fresh))
            for module in sd.SCENARIO_MERGED_MODULES:
                kept = [r for r in data[module] if int(r.get("id", 0)) < 100]
                fresh_extra = sd.fresh_extra_rows(module)
                data[module][:] = [*kept, *deepcopy(fresh_extra)]
        return {"ok": True, "message": "补录场景已重置为 BH64 第六回次退回补充、小王已领单的初始状态",
                "state": self.scenario_state()}


def _application_view(app: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": app.get("id"),
        "申请编号": app.get("申请编号"),
        "幂等键": app.get("幂等键"),
        "钻孔编号": app.get("钻孔编号"),
        "申请人": app.get("申请人"),
        "申请状态": app.get("申请状态") or app.get("status"),
        "receipt_no": app.get("receipt_no"),
        "attempts": app.get("attempts", []),
    }


workflow = SupplementWorkflow()


# ---------------------------------------------------------------------------
# 注册为通用模块「补录工作单」，使 /api/supplement_order 通用列表/动作可用
# ---------------------------------------------------------------------------

class SupplementOrderService(BaseModuleService):
    MODULE = "supplement_order"
    ENTITY = "补录工作单"
    OPERATION_TERM = "领取工单"
    LIST_FIELDS = [
        "工单编号", "钻孔编号", "run_no", "回次名称", "缺口类型",
        "派单人", "领取人", "接手人", "status", "备注说明",
    ]
    REQUIRED_FIELDS = ["工单编号", "钻孔编号", "回次名称"]
    STATUS_ORDER = ["待领取", "已领取", "已交接", "已接手", "已挂起", "已验收"]
    ACTION_RULES = {
        "领取": "已领取",
        "交付材料": "已领取",
        "交班交接": "已交接",
        "接手签收": "已接手",
        "挂起回次": "已挂起",
        "恢复办理": "已接手",
        "验收通过": "已验收",
    }
    NEGATIVE_ACTIONS = ["挂起回次"]

    def _create_entry(self, values: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str]]:
        missing = [
            field for field in self.REQUIRED_FIELDS
            if not str(values.get(field) or "").strip()
        ]
        if missing:
            return None, ["register_missing_" + field for field in missing]
        bh_no = str(values.get("钻孔编号") or "").strip()
        run_no = parse_run_no(values.get("run_no") or values.get("回次") or values.get("回次名称"))
        if run_no is None:
            return None, ["invalid_run_no_回次"]
        if not any(r.get("钻孔编号") == bh_no for r in store.rows("borehole_record")):
            return None, [f"cross_ref_parent_not_found_钻孔编号_{bh_no}"]
        rows = store.rows(self.MODULE)
        if any(str(r.get("钻孔编号")) == bh_no and int(r.get("run_no", -1)) == run_no
               and r.get("status") != "已取消" for r in rows):
            return None, [f"duplicate_active_order_{bh_no}_R{run_no}"]
        now = now_str()
        oid = next_id(rows)
        order_no = str(values.get("工单编号") or f"BLD-{bh_no}-R{run_no:02d}-{oid:03d}")
        linked_log = next(
            (l for l in store.rows("drilling_log")
             if str(l.get("钻孔编号")) == bh_no and canonical_run(l) == run_no
             and l.get("status") == "需补充"),
            None,
        )
        entry = {
            "id": oid,
            "status": "待领取",
            "pending": True,
            "abnormal": False,
            "工单编号": order_no,
            "钻孔编号": bh_no,
            "run_no": run_no,
            "回次": run_name_cn(run_no),
            "回次名称": run_name_cn(run_no),
            "缺口类型": str(values.get("缺口类型") or "回次缺口派单"),
            "缺口说明": str(values.get("缺口说明") or values.get("派单原因") or ""),
            "来源日志ID": linked_log["id"] if linked_log else None,
            "来源日志编号": linked_log.get("日志编号", "") if linked_log else "",
            "派单人": str(values.get("派单人") or "班长"),
            "派单时间": now,
            "派单原因": str(values.get("派单原因") or values.get("备注说明") or "从钻孔资料回次缺口派补录工作单。"),
            "领取人": "",
            "领取班组": "",
            "领取时间": "",
            "领取原因": "",
            "交班人": "",
            "交班时间": "",
            "接手人": "",
            "接手时间": "",
            "correction_id": None,
            "关联更正编号": "",
            "materials": [],
            "events": [{
                "seq": 1, "at": now, "type": "派单",
                "actor": str(values.get("派单人") or "班长"),
                "action": "dispatch",
                "reason": "通过通用登记接口派单",
                "detail": {"钻孔编号": bh_no, "run_no": run_no},
            }],
            "completion": None,
            "accepted_at": "",
            "accepted_by": "",
            "adopted_log_id": None,
            "adopted_log_no": "",
            "correction_warning": "",
            "备注说明": str(values.get("备注说明") or ""),
        }
        rows.append(entry)
        return entry, []

    def run_action(self, entry_id: int, action: str, remark: str | None = None):  # type: ignore[override]
        order = store.find(self.MODULE, entry_id)
        if order is None:
            return None, f"{self.ENTITY} {entry_id} 不存在或已归档"
        try:
            if action == "领取":
                result = workflow.claim(entry_id, {"actor": remark or order.get("领取人") or "小王"})
            elif action == "交付材料":
                result = workflow.deliver_material(entry_id, {
                    "actor": remark or order.get("领取人") or "小王",
                    "log_id": order.get("来源日志ID"),
                })
            elif action in ("交班交接", "交接"):
                result = workflow.handover(entry_id, {
                    "from_actor": remark or order.get("领取人") or "小王",
                    "to_actor": "接班人",
                })
            elif action in ("接手签收", "接手"):
                result = workflow.receive(entry_id, {"actor": remark or order.get("接手人") or "接班人"})
            elif action == "挂起回次":
                result = workflow.suspend(entry_id, {"actor": remark or order.get("接手人") or "接班人"})
            elif action == "恢复办理":
                result = workflow.resume(entry_id, {"actor": remark or order.get("接手人") or "接班人"})
            elif action == "验收通过":
                result = workflow.accept_order(entry_id, {
                    "actor": remark or order.get("接手人") or "接班人",
                    "log_id": order.get("来源日志ID"),
                })
            else:
                return None, f"动作「{action}」不属于{self.MODULE}可执行范围"
        except ScenarioError as exc:
            return None, exc.message
        return store.find(self.MODULE, entry_id), result.get("message", f"{self.ENTITY}动作完成")


class InstrumentCorrectionService(BaseModuleService):
    """仪表更正凭证：通用列表/详情 + 「核准更正」动作委派给场景工作流。"""

    MODULE = "instrument_correction"
    ENTITY = "仪表更正凭证"
    LIST_FIELDS = ["更正编号", "凭证类型", "钻孔编号", "run_no", "回次名称", "关联工单",
                   "仪器编号", "签署状态", "签署人", "复核状态", "差异说明", "备注说明"]
    REQUIRED_FIELDS = ["更正编号", "钻孔编号"]
    STATUS_ORDER = ["待复核", "已核准"]
    ACTION_RULES = {"核准更正": "已核准"}
    NEGATIVE_ACTIONS = []

    def run_action(self, entry_id: int, action: str, remark: str | None = None):  # type: ignore[override]
        corr = store.find(self.MODULE, entry_id)
        if corr is None:
            return None, f"{self.ENTITY} {entry_id} 不存在或已归档"
        if action in ("核准更正", "复核通过", "核准"):
            try:
                result = workflow.approve_correction(
                    entry_id, {"actor": remark or "技术负责人"})
            except ScenarioError as exc:
                return None, exc.message
            return store.find(self.MODULE, entry_id), result["message"]
        return None, f"动作「{action}」不属于{self.MODULE}可执行范围"


class RunReleaseService(BaseModuleService):
    """回次放行记录：通用查询；送达动作委派给场景工作流。"""

    MODULE = "run_release"
    ENTITY = "回次放行记录"
    LIST_FIELDS = ["放行编号", "钻孔编号", "run_no", "回次名称", "order_no",
                   "log_no", "credential_no", "status", "created_at", "delivered_at"]
    REQUIRED_FIELDS = ["放行编号", "钻孔编号"]
    STATUS_ORDER = ["待送达", "已送达"]
    ACTION_RULES = {"送达": "已送达"}
    NEGATIVE_ACTIONS = []

    def run_action(self, entry_id: int, action: str, remark: str | None = None):  # type: ignore[override]
        if action in ("送达", "送达放行"):
            try:
                result = workflow.deliver_release(release_id=entry_id)
            except ScenarioError as exc:
                return None, exc.message
            rel = store.find(self.MODULE, entry_id)
            return rel, result.get("message", "回次放行已送达")
        return None, f"动作「{action}」不属于{self.MODULE}可执行范围"


class FinalHoleApplicationService(BaseModuleService):
    """终孔申请：通用查询/登记；提交终孔走场景幂等接口逻辑。"""

    MODULE = "final_hole_application"
    ENTITY = "终孔申请"
    LIST_FIELDS = ["申请编号", "幂等键", "钻孔编号", "申请人", "申请入口",
                   "申请状态", "创建时间", "receipt_no", "备注说明"]
    REQUIRED_FIELDS = ["申请编号", "钻孔编号"]
    STATUS_ORDER = ["待提交", "待补核", "已回执"]
    ACTION_RULES = {"提交终孔": "已回执"}
    NEGATIVE_ACTIONS = []

    def run_action(self, entry_id: int, action: str, remark: str | None = None):  # type: ignore[override]
        app = store.find(self.MODULE, entry_id)
        if app is None:
            return None, f"{self.ENTITY} {entry_id} 不存在或已归档"
        if action in ("提交终孔", "确认终孔"):
            bh_no = str(app.get("钻孔编号", ""))
            payload: dict[str, Any] = {"actor": app.get("申请人") or "班长",
                                       "application_no": app.get("申请编号"),
                                       "idempotency_key": app.get("幂等键")}
            if remark:
                payload["note"] = remark
            try:
                result = workflow.submit_final_hole(bh_no, payload)
            except ScenarioError as exc:
                return None, exc.message
            return result.get("receipt") or app, result["message"]
        return None, f"动作「{action}」不属于{self.MODULE}可执行范围"


class FinalHoleReceiptService(BaseModuleService):
    """终孔回执：只读为主，通用列表/详情可核对实际采用日志。"""

    MODULE = "final_hole_receipt"
    ENTITY = "终孔回执"
    LIST_FIELDS = ["回执编号", "申请编号", "幂等键", "钻孔编号", "签发时间",
                   "签发人", "终孔结论", "更正仍待复核"]
    REQUIRED_FIELDS = ["回执编号", "钻孔编号"]
    STATUS_ORDER = ["已回执"]
    ACTION_RULES: dict[str, str] = {}
    NEGATIVE_ACTIONS: list[str] = []
