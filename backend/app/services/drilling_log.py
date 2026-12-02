"""钻探日志领域服务：跨模块约束 — 日志绑定钻孔回次，填写前钻孔需已钻进。"""
from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService
from app.services.supplement import ScenarioError, canonical_run, workflow
from app.store import store


class DrillingLogService(BaseModuleService):
    MODULE = "drilling_log"
    ENTITY = "钻探记录"
    OPERATION_TERM = "提交日志"
    ACTION_HOLD = None
    LIST_FIELDS = ["钻孔编号", "日志编号", "钻进回次", "run_no", "进尺深度", "岩芯采取率",
                   "钻进异常", "记录人", "记录时间", "验收凭据", "备注说明"]
    REQUIRED_FIELDS = ["钻孔编号", "钻进回次", "进尺深度"]
    STATUS_ORDER = ["待填写", "已填写", "已审阅", "需补充", "已验收"]
    ACTION_RULES = {"提交日志": "已填写", "审阅通过": "已审阅", "退回补充": "需补充"}
    NEGATIVE_ACTIONS = []

    def run_action(self, entry_id: int, action: str, remark: str | None = None):  # type: ignore[override]
        """补录场景的「验收」动作：找到该回次关联的原补录工单，按本日志验收。

        其余通用动作（提交日志/审阅通过/退回补充）仍走基类状态机。
        """
        if action in ("验收", "验收通过", "补录验收"):
            log = store.find(self.MODULE, entry_id)
            if log is None:
                return None, f"{self.ENTITY} {entry_id} 不存在或已归档"
            order = next(
                (o for o in store.rows("supplement_order") if o.get("来源日志ID") == entry_id),
                None,
            )
            if order is None:
                rn = canonical_run(log)
                order = next(
                    (o for o in store.rows("supplement_order")
                     if str(o.get("钻孔编号")) == str(log.get("钻孔编号"))
                     and int(o.get("run_no", -1)) == int(rn or -1)),
                    None,
                )
            if order is None:
                return None, "该回次没有关联补录工作单，无法按补录流程验收"
            try:
                result = workflow.accept_order(
                    order["id"], {"actor": remark or "接班人", "log_id": entry_id})
            except ScenarioError as exc:
                return None, exc.message
            return store.find(self.MODULE, entry_id), result["message"]
        return super().run_action(entry_id, action)

    def _check_cross_constraint(
        self, entry: dict[str, Any], action: str, target: str
    ) -> str | None:
        """提交日志前钻孔须已开钻；审阅通过前须检查钻进异常。"""
        if action == "提交日志":
            bh_id = entry.get("钻孔编号", "")
            bh_rows = store.rows("borehole_record")
            bh = next((r for r in bh_rows if r.get("钻孔编号") == bh_id), None)
            if not bh:
                return f"cross_constraint_drilling_log_{bh_id}_borehole_not_found"
            if bh.get("status") == "待开孔":
                return f"cross_constraint_drilling_log_{bh_id}_borehole_not_started"
        if action == "审阅通过":
            # 如果有钻进异常记录，先确认地层是否标记
            if str(entry.get("钻进异常", "")).strip():
                anomaly = str(entry.get("钻进异常", ""))
                if "异常" in anomaly or "孔壁坍塌" in anomaly or "埋钻" in anomaly:
                    return f"cross_constraint_drilling_log_anomaly_detected"
        return None

    def get_drilling_progress(self, borehole_id: str) -> dict[str, Any]:
        """获取单孔钻进进度。"""
        rows = store.rows(self.MODULE)
        bh_logs = [r for r in rows if r.get("钻孔编号") == borehole_id]
        total_rounds = len(bh_logs)
        completed = sum(1 for r in bh_logs if r.get("status") == "已审阅")
        total_depth = 0.0
        for r in bh_logs:
            try:
                depth = float(str(r.get("进尺深度", "0")).replace("m", "").strip())
                total_depth += depth
            except (ValueError, TypeError):
                continue
        return {
            "borehole_id": borehole_id,
            "rounds": total_rounds,
            "completed_rounds": completed,
            "total_drilled_depth_m": round(total_depth, 2),
            "progress_pct": round(completed / total_rounds * 100, 1) if total_rounds else 0,
        }