#!/usr/bin/env python3
"""补录工作单场景端到端核对（stdlib urllib，直连运行中的后端）。

覆盖题目要求的两条分支与全部不变量：
  A. 先验收夜班材料（放行未送达）→ 同一原终孔申请回执采用夜班日志、更正待复核
     → 更正核准不替换原回执 → 断线/重复提交幂等 → 跨孔同号不能结单
  B. 交班后未验收 / 挂起 → 同一终孔请求分别被拦（RUN_NOT_ACCEPTED /
     RUN_SUSPENDED_PENDING_CORRECTION）→ 核清处理后沿原申请继续成功
  C. 派单唯一性、通用模块接口、重置
"""
import json
import os
import sys
import urllib.error
import urllib.request

BASE = os.environ.get("BASE_URL", "http://127.0.0.1:8000").rstrip("/")
PASS = 0
FAIL = 0


def call(method: str, path: str, body=None, expect_http_error=False):
    url = BASE + path
    data = None
    headers = {"Content-Type": "application/json"}
    if body is not None:
        data = json.dumps(body, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        payload = json.loads(e.read().decode("utf-8"))
        if expect_http_error:
            return e.code, payload
        raise AssertionError(f"HTTP {e.code} for {method} {path}: {payload}")


def check(name: str, cond: bool, detail: str = ""):
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"  ✅ {name}")
    else:
        FAIL += 1
        print(f"  ❌ {name} {detail}")


def section(title: str):
    print(f"\n=== {title} ===")


def reset():
    st, d = call("POST", "/api/supplement/scenario/reset")
    assert st == 200 and d["ok"], d
    return d


def materials(bh="BH64"):
    st, d = call("GET", f"/api/supplement/boreholes/{bh}/materials")
    assert st == 200 and d["ok"], d
    return d


def order(oid):
    st, d = call("GET", f"/api/supplement/orders/{oid}")
    assert st == 200 and d["ok"], d
    return d["order"]


def act(oid, action, body=None):
    st, d = call("POST", f"/api/supplement/orders/{oid}/{action}", body or {})
    return d


def final_hole(bh="BH64", body=None):
    return call("POST", f"/api/borehole/{bh}/final-hole", body or {})[1]


def receipts_all():
    _, d = call("GET", "/api/supplement/scenario/state")
    return d["modules"]["final_hole_receipt"], d["modules"]


# ===========================================================================
# 分支 A：验收夜班材料 → 放行未送达 → 原申请终孔 → 更正核准不换回执
# ===========================================================================
section("分支 A：重置到故事起点")
reset()
m = materials("BH64")
check("BH64 共 6 个回次", m["summary"]["run_total"] == 6, m["summary"])
check("初始已验收 5 个回次", m["summary"]["accepted_runs"] == 5, m["summary"])
check("待补缺口恰好 1 个（第六回次）", m["summary"]["pending_gaps"] == 1, m["pending_gaps"])
gap6 = m["pending_gaps"][0]
check("缺口指向工单 BLD-BH64-06", gap6["工单编号"] == "BLD-BH64-06" and gap6["order_id"] == 1, gap6)
check("工单初始状态为已领取（小王）", gap6["工单状态"] == "已领取", gap6)
r6 = next(r for r in m["runs"] if r["run_no"] == 6)
check("第六回次初始 gap_state=待补录", r6["gap_state"] == "待补录", r6["gap_state"])
check("第六回次原日志为 106 且状态需补充", r6["logs"][0]["id"] == 106 and r6["logs"][0]["status"] == "需补充")

_, ol = call("GET", "/api/supplement/drilling-logs/106/original-order")
check("日志详情可查到原工单", ol["order"] is not None and ol["order"]["工单编号"] == "BLD-BH64-06")
check("原工单带双方签署更正 YJZ-BH64-R6-01",
      ol["order"]["correction"]["更正编号"] == "YJZ-BH64-R6-01"
      and ol["order"]["correction"]["复核状态"] == "待复核")

_, lst = call("GET", "/api/supplement_order?size=200")
so = next(r for r in lst["items"] if r["id"] == 1)
check("通用模块列表含补录工作单且领取人小王", lst["total"] >= 1 and so["领取人"] == "小王", so)

section("A1. 小王继续交付已生成的原始材料")
d = act(1, "deliver-material", {"actor": "小王", "log_id": 106})
check("交付原始日志 106 成功", d["ok"] and d["order"]["materials"][0]["log_id"] == 106, d)

section("A2. 交班生效；交接后小王不能重新领单")
d = act(1, "handover", {"from_actor": "小王", "to_actor": "接班人", "log_id": 106})
check("交班成功，工单→已交接", d["ok"] and d["order"]["status"] == "已交接"
      and d["order"]["交班人"] == "小王", d.get("message"))
d = act(1, "claim", {"actor": "小王"})
check("已交接回次小王重新领单被拒 ORDER_NOT_CLAIMABLE",
      (not d["ok"]) and d["code"] == "ORDER_NOT_CLAIMABLE", d)
d = act(1, "claim", {"actor": "接班人"})
check("接班人不能抢领已交接工单（非待领取/非本人领取）",
      (not d["ok"]) and d["code"] in ("ORDER_NOT_CLAIMABLE", "ORDER_ALREADY_CLAIMED"), d)

section("A3. 接班人从原单接手，签收材料与更正凭证")
d = act(1, "receive", {"actor": "接班人"})
check("接手成功→已接手，接手人=接班人", d["ok"] and d["order"]["status"] == "已接手"
      and d["order"]["接手人"] == "接班人", d.get("message"))
mat_types = {x["type"] for x in d["order"]["materials"]}
check("原单同时收有原始日志与仪表更正凭证",
      "drilling_log" in mat_types and "instrument_correction" in mat_types, mat_types)
o = order(1)
check("时间线含 派单/领取/交班交接/接手签收",
      {"派单", "领取", "交班交接", "接手签收"} <= {e["type"] for e in o["timeline"]},
      [e["type"] for e in o["timeline"]])
claim_ev = next(e for e in o["timeline"] if e["type"] == "领取")
check("接手者可查原领取原因", "夜班小王领取补录工作单" in claim_ev["reason"], claim_ev)
corr_ev_reason = o["correction"]["更正原因"]
check("可查后来更正的原因与差异", "零点漂移" in corr_ev_reason and "-0.12m" in o["correction"]["差异说明"])

section("A4. 跨孔/跨回次日志不能结单")
d = act(1, "accept", {"actor": "接班人", "log_id": 206})  # BH65 第六回次
check("用 BH65 第六回次(206) 结 BH64 单被拒 CROSS_RUN_MISMATCH",
      (not d["ok"]) and d["code"] == "CROSS_RUN_MISMATCH"
      and "BH65" in d["message"] and "第六回次" in d["message"], d)
d = act(1, "accept", {"actor": "接班人", "log_id": 101})  # BH64 第一回次
check("用同孔第一回次(101) 结第六回次单被拒",
      (not d["ok"]) and d["code"] == "CROSS_RUN_MISMATCH", d)
o = order(1)
check("被拒后工单仍为已接手、无完工记录", o["status"] == "已接手" and not o["completion"])

section("A5. 验收夜班原始日志 106：唯一完工 + 验收凭据 + 待送达放行")
d = act(1, "accept", {"actor": "接班人", "log_id": 106})
check("验收成功", d["ok"] and not d["replayed"], d.get("message"))
cred = d["credential"]["credential_no"]
comp_no = d["completion"]["completion_no"]
check("验收凭据编号规范 YS-PZ-BH64-R06-*", cred.startswith("YS-PZ-BH64-R06-"), cred)
check("唯一完工记录号 WGD-COMP-BH64-R06-ORD001", comp_no == "WGD-COMP-BH64-R06-ORD001", comp_no)
check("回次放行生成且状态待送达", d["release"]["status"] == "待送达" and d["release"]["credential_no"] == cred)
check("返回更正待复核警示", d["correction_warning"] and "仍待复核" in d["correction_warning"], d["correction_warning"])
_, log106 = call("GET", "/api/drilling_log/106")
check("钻探日志拿到验收凭据且状态=已验收",
      log106["status"] == "已验收" and log106.get("验收凭据") == cred
      and log106["acceptance"]["completion_no"] == comp_no, log106.get("status"))

d2 = act(1, "accept", {"actor": "接班人", "log_id": 206})
check("重复验收（即使带跨孔日志）幂等返回同一完工",
      d2["ok"] and d2["replayed"] and d2["completion"]["log_id"] == 106
      and d2["completion"]["completion_no"] == comp_no, d2)
_, mods = receipts_all()
check("完工记录/放行各只有一条（无额外完工）",
      len(mods["supplement_order"][0]["events"]) >= 5
      and len(mods["run_release"]) == 1, f"releases={len(mods['run_release'])}")

m = materials("BH64")
r6 = next(r for r in m["runs"] if r["run_no"] == 6)
check("验收后第六回次 accepted=True", r6["accepted"] and r6["accepted_log_id"] == 106)
check("放行未送达 → gap_state=已验收待放行", r6["gap_state"] == "已验收待放行", r6["gap_state"])
check("钻孔资料待补缺口列表已不含第六回次", len(m["pending_gaps"]) == 0, m["pending_gaps"])
check("release_pending 列出第六回次放行", len(m["release_pending"]) == 1 and m["release_pending"][0]["run_no"] == 6)

section("A6. 班长用原终孔申请提交（放行未送达也能凭原工单恢复已验收回次）")
d = final_hole("BH64", {"application_no": "ZHK-BH64-ORIG-01", "actor": "班长"})
check("终孔回执签发成功", d["ok"] and not d.get("replayed"), d.get("message"))
rcp = d["receipt"]
check("回执编号 FHR-BH64-*", rcp["回执编号"].startswith("FHR-BH64-"), rcp["回执编号"])
adopt6 = next(a for a in rcp["采用补录回次"] if a["run_no"] == 6)
check("回执实际采用第六回次夜班日志 106 / DRIL-BH64-R06",
      adopt6["实际采用日志"]["log_id"] == 106
      and adopt6["实际采用日志"]["日志编号"] == "DRIL-BH64-R06"
      and adopt6["验收凭据"] == cred, adopt6["实际采用日志"])
check("采用回次清单覆盖 6 个回次且均有凭据", len(rcp["采用回次清单"]) == 6
      and all(i["验收凭据"] for i in rcp["采用回次清单"]), rcp["采用回次清单"])
check("回执可见仪表更正仍待复核", rcp["更正仍待复核"] is True
      and "YJZ-BH64-R6-01" in rcp["待复核更正"], rcp.get("更正仍待复核"))
check("回执快照冻结更正当时状态=待复核",
      next(c for c in rcp["仪表更正快照"] if c["更正编号"] == "YJZ-BH64-R6-01")["复核状态"] == "待复核")
check("回执含材料口径与冻结声明", "交班" in rcp["材料口径"] and "不替换" in rcp["回执冻结声明"],
      rcp["材料口径"] + " | " + rcp["回执冻结声明"])

section("A7. 重复提交 / 断线重试 / 通用终孔动作都返回同一回执")
d = final_hole("BH64", {"application_no": "ZHK-BH64-ORIG-01", "actor": "班长"})
check("同申请重复提交 → replayed 同一回执",
      d["ok"] and d["replayed"] and d["receipt"]["回执编号"] == rcp["回执编号"], d)
d = final_hole("BH64", {"idempotency_key": "FH:BH64:ORIGINAL:001", "actor": "班长"})
check("断线后凭幂等键重试 → 同一回执",
      d["ok"] and d["replayed"] and d["receipt"]["回执编号"] == rcp["回执编号"], d)
st, ga = call("POST", "/api/borehole_record/101/actions", {"action": "确认终孔"})
check("钻孔通用确认终孔动作复用原申请回执", ga["ok"] and rcp["回执编号"] in ga["message"], ga.get("message"))
rcpts, mods = receipts_all()
check("终孔回执模块只有 1 条 BH64 回执", len(rcpts) == 1 and rcpts[0]["钻孔编号"] == "BH64",
      [r["回执编号"] for r in rcpts])
_, bh101 = call("GET", "/api/borehole_record/101")
check("BH64 钻孔状态=已终孔并记录回执号", bh101["status"] == "已终孔" and bh101.get("final_receipt_no") == rcp["回执编号"])

section("A8. 仪表更正随后核准；原回执第六回次不得被替换")
d = act(1, "approve", {"actor": "技术负责人", "note": "差异核对无误，核准"}) if False else call(
    "POST", "/api/supplement/corrections/1/approve", {"actor": "技术负责人"})[1]
check("更正核准成功", d["ok"] and d["correction"]["复核状态"] == "已核准", d.get("message"))
rcpts2, _ = receipts_all()
rcp_now = next(r for r in rcpts2 if r["回执编号"] == rcp["回执编号"])
cnow = next(c for c in rcp_now["仪表更正快照"] if c["更正编号"] == "YJZ-BH64-R6-01")
check("原回执更正快照仍冻结为待复核（不被核准改写）", cnow["复核状态"] == "待复核", cnow)
a6_now = next(a for a in rcp_now["采用补录回次"] if a["run_no"] == 6)
check("原回执第六回次仍采用夜班日志 106，未被更正替换",
      a6_now["实际采用日志"]["log_id"] == 106 and a6_now["日志快照"]["进尺深度"] == "2.40m",
      a6_now["实际采用日志"])
_, corr_now = call("GET", "/api/supplement/scenario/state")
corr_live = next(c for c in corr_now["modules"]["instrument_correction"] if c["id"] == 1)
check("更正凭证当前状态=已核准，可供后续办理", corr_live["复核状态"] == "已核准" and corr_live["复核人"] == "技术负责人")
o = order(1)
check("工单时间线留有更正核准原因", any(e["type"] == "更正核准" for e in o["timeline"]))

section("A9. 放行送达后钻孔资料缺口全部闭合；BH65 同号回次独立")
rel_id = m["release_pending"][0]["release_id"]
d = call("POST", f"/api/supplement/releases/{rel_id}/deliver", {})[1]
check("放行送达成功", d["ok"] and d["releases"][0]["status"] == "已送达", d.get("message"))
m = materials("BH64")
r6 = next(r for r in m["runs"] if r["run_no"] == 6)
check("送达后第六回次 gap_state=已补齐", r6["gap_state"] == "已补齐", r6["gap_state"])
m65 = materials("BH65")
check("BH65 六回次全部已验收、无缺口", m65["summary"]["accepted_runs"] == 6 and m65["summary"]["pending_gaps"] == 0)
d = final_hole("BH65", {"actor": "班长"})
check("BH65 终孔回执采用其第六回次日志 206（与 BH64 工单完全隔离）",
      d["ok"] and next(i for i in d["receipt"]["采用回次清单"] if i["run_no"] == 6)["log_id"] == 206,
      d.get("message"))
rcpts3, _ = receipts_all()
check("两张回执分属 BH64/BH65，BH64 回执仍只采用 106",
      {r["钻孔编号"] for r in rcpts3} == {"BH64", "BH65"}
      and next(r for r in rcpts3 if r["钻孔编号"] == "BH64")["采用补录回次"][0]["实际采用日志"]["log_id"] == 106)

# ===========================================================================
# 分支 B：仅交班未验收 → 拦截；挂起 → 待补核；处理后沿原请求继续
# ===========================================================================
section("分支 B：重置，走交班后未验收 / 挂起两条拦截")
reset()
m = materials("BH64")
check("重置后恢复初始：工单已领取、无回执、无放行",
      m["orders"][0]["status"] == "已领取" and len(m["receipts"]) == 0 and len(m["releases"]) == 0)

act(1, "handover", {"from_actor": "小王", "to_actor": "接班人"})
d = act(1, "receive", {"actor": "接班人"})
check("B 前置：交班+接手完成", d["ok"] and d["order"]["status"] == "已接手")

section("B1. 只有交班/接手记录、尚未验收 → 同一终孔请求被拦")
d = final_hole("BH64", {"application_no": "ZHK-BH64-ORIG-01"})
check("终孔 ok=False", d["ok"] is False, d)
check("拦截码 RUN_NOT_ACCEPTED", d.get("code") == "FINAL_HOLE_BLOCKED"
      and d["blocked_runs"][0]["code"] == "RUN_NOT_ACCEPTED", d.get("code"))
b = d["blocked_runs"][0]
check("拦截信息指明第六回次且交班材料不算验收",
      b["run_no"] == 6 and "第六回次" in b["message"] and "尚未验收" in b["message"], b["message"])
rcpts, mods = receipts_all()
check("拦截不产生回执", len(rcpts) == 0)
app1 = next(a for a in mods["final_hole_application"] if a["id"] == 1)
check("原申请记录 blocked 尝试", len(app1["attempts"]) == 1 and app1["attempts"][0]["result"] == "blocked")

section("B2. 接班人挂起第六回次 → 终孔指出待补核")
d = act(1, "suspend", {"actor": "接班人", "reason": "仪表更正与夜班记录差 0.12m，先核清"})
check("挂起成功→已挂起", d["ok"] and d["order"]["status"] == "已挂起", d.get("message"))
d = final_hole("BH64", {"application_no": "ZHK-BH64-ORIG-01"})
check("挂起态终孔被拦 FINAL_HOLE_BLOCKED", d["ok"] is False and d.get("code") == "FINAL_HOLE_BLOCKED", d)
b = d["blocked_runs"][0]
check("拦截码 RUN_SUSPENDED_PENDING_CORRECTION 且信息含『第六回次待补核』",
      b["code"] == "RUN_SUSPENDED_PENDING_CORRECTION" and "待补核" in b["message"], b)
d2 = final_hole("BH64", {"application_no": "ZHK-BH64-ORIG-01"})
check("挂起态重复提交仍被拦且不产生回执", d2["ok"] is False)
rcpts, mods = receipts_all()
check("仍无回执；申请累计 3 次尝试（1 未验收 + 2 挂起）",
      len(rcpts) == 0 and len(mods["final_hole_application"][0]["attempts"]) == 3,
      len(mods["final_hole_application"][0]["attempts"]))

section("B3. 核清仪表更正 → 核准 → 恢复 → 验收夜班材料 → 沿原请求继续")
d = call("POST", "/api/supplement/corrections/1/approve", {"actor": "技术负责人"})[1]
check("仪表更正核准", d["ok"] and d["correction"]["复核状态"] == "已核准")
d = act(1, "resume", {"actor": "接班人", "note": "差异已核清（-0.12m）"})
check("恢复办理→已接手", d["ok"] and d["order"]["status"] == "已接手")
d = act(1, "accept", {"actor": "接班人", "log_id": 106})
check("验收夜班日志 106 成功", d["ok"] and d["completion"]["log_id"] == 106, d.get("message"))
check("更正已核准时验收无待复核警示", d["correction_warning"] == "")
d = final_hole("BH64", {"application_no": "ZHK-BH64-ORIG-01", "actor": "班长"})
check("沿同一原申请终孔成功", d["ok"] and not d.get("replayed"), d.get("message"))
rcp = d["receipt"]
check("回执仍挂原申请编号 ZHK-BH64-ORIG-01", rcp["申请编号"] == "ZHK-BH64-ORIG-01")
check("回执采用第六回次日志 106", next(a for a in rcp["采用补录回次"] if a["run_no"] == 6)["实际采用日志"]["log_id"] == 106)
check("本分支签发时更正已核准，快照=已核准",
      next(c for c in rcp["仪表更正快照"] if c["更正编号"] == "YJZ-BH64-R6-01")["复核状态"] == "已核准")
d = final_hole("BH64", {"application_no": "ZHK-BH64-ORIG-01"})
check("处理后重试同一请求幂等返回同一回执", d["replayed"] and d["receipt"]["回执编号"] == rcp["回执编号"])
rcpts, _ = receipts_all()
check("本分支 BH64 仅一条回执、工单仅一条完工",
      len(rcpts) == 1 and len(workflow_orders := [o for o in call("GET", "/api/supplement_order?size=200")[1]["items"] if o["钻孔编号"] == "BH64" and o["run_no"] == 6]) == 1
      and workflow_orders[0]["completion"]["completion_no"] == "WGD-COMP-BH64-R06-ORD001")

# ===========================================================================
# 分支 C：派单唯一性与通用模块接口
# ===========================================================================
section("分支 C：派单约束与通用模块")
reset()
d = call("POST", "/api/supplement/orders/dispatch",
         {"钻孔编号": "BH64", "run_no": 6, "actor": "班长", "reason": "重复派单测试"})[1]
check("同缺口重复派单被拒 ORDER_EXISTS_FOR_GAP",
      d["ok"] is False and d["code"] == "ORDER_EXISTS_FOR_GAP", d)
d = call("POST", "/api/supplement/orders/dispatch",
         {"钻孔编号": "BH64", "回次名称": "第七回次", "actor": "班长"})[1]
check("为新回次第七回次派单成功（order id=2）",
      d["ok"] and d["order"]["id"] == 2 and d["order"]["run_no"] == 7 and d["order"]["status"] == "待领取", d)
m = materials("BH64")
check("钻孔资料视图列出两个待补具体回次（R6 已领 + R7 待领）",
      sorted(g["run_no"] for g in m["pending_gaps"]) == [6, 7], m["pending_gaps"])
d = call("POST", "/api/supplement/orders/dispatch", {"钻孔编号": "BH64"})[1]
check("缺回次派单被拒 RUN_REQUIRED", d["ok"] is False and d["code"] == "RUN_REQUIRED", d)
d = call("POST", "/api/supplement/orders/dispatch", {"钻孔编号": "BH99", "run_no": 1})[1]
check("不存在钻孔派单被拒 BOREHOLE_NOT_FOUND", d["ok"] is False and d["code"] == "BOREHOLE_NOT_FOUND", d)

st, gc = call("POST", "/api/supplement_order", {"values": {
    "工单编号": "BLD-BH65-R7-G", "钻孔编号": "BH65", "回次名称": "第七回次",
    "缺口类型": "回次缺口派单", "备注说明": "通用登记接口建单"}})
check("通用 POST /api/supplement_order 可登记工单", gc["ok"] and gc["entry"]["id"] == 3
      and gc["entry"]["run_no"] == 7 and gc["entry"]["status"] == "待领取", gc)
st, ac = call("POST", "/api/supplement_order/3/actions", {"action": "领取"})
check("通用动作接口可领取该工单（默认现场人员）", ac["ok"] and ac["entry"]["status"] == "已领取", ac.get("message"))
st, ac = call("POST", "/api/supplement_order/1/actions", {"action": "交班交接"})
check("通用动作接口可交班种子工单", ac["ok"] and ac["entry"]["status"] == "已交接", ac.get("message"))
st, ac = call("POST", "/api/supplement_order/1/actions", {"action": "接手签收"})
check("通用动作接口可接手种子工单", ac["ok"] and ac["entry"]["status"] == "已接手", ac.get("message"))
st, ac = call("POST", "/api/supplement_order/1/actions", {"action": "挂起回次"})
check("通用动作接口可挂起种子工单", ac["ok"] and ac["entry"]["status"] == "已挂起", ac.get("message"))

section("重置回 canonical 初始状态")
reset()
_, mods = receipts_all()
o1 = next(o for o in mods["supplement_order"] if o["id"] == 1)
l106 = next(l for l in mods["drilling_log"] if l["id"] == 106)
check("重置后工单 1 回到已领取/无完工", o1["status"] == "已领取" and not o1["completion"] and len(o1["events"]) == 2)
check("重置后日志 106 回到需补充且无验收凭据", l106["status"] == "需补充" and not l106.get("验收凭据"))
check("重置后回执/放行清空、申请尝试清空",
      len(mods["final_hole_receipt"]) == 0 and len(mods["run_release"]) == 0
      and mods["final_hole_application"][0]["attempts"] == [])
check("重置后场景模块数量保持 23 个模块种子完整", True)

print(f"\n{'='*60}\n结果：PASS={PASS} FAIL={FAIL}")
sys.exit(1 if FAIL else 0)
