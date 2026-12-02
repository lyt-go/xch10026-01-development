#!/usr/bin/env python3
"""通过通用资源接口 /api/{module}/{id}/actions 走完整故事，验证模块注册与别名。"""
import json
import os
import sys
import urllib.error
import urllib.request

BASE = os.environ.get("BASE_URL", "http://127.0.0.1:8000").rstrip("/")
PASS = FAIL = 0


def call(method, path, body=None):
    data = json.dumps(body, ensure_ascii=False).encode() if body is not None else None
    req = urllib.request.Request(BASE + path, data=data,
                                 headers={"Content-Type": "application/json"}, method=method)
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            return r.status, json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read().decode())


def check(name, cond, detail=""):
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"  ✅ {name}")
    else:
        FAIL += 1
        print(f"  ❌ {name} {detail}")


def action(module, rid, act, remark=None):
    body = {"action": act}
    if remark:
        body["remark"] = remark
    st, d = call("POST", f"/api/{module}/{rid}/actions", body)
    return st, d


print("=== 通用接口驱动：重置 ===")
st, d = call("POST", "/api/supplement/scenario/reset")
check("reset ok", d.get("ok"), d)

print("=== 别名模块键可访问同一工单表 ===")
st, d = call("GET", "/api/supplement_work_order?size=200")
check("alias supplement_work_order 列表", st == 200 and d["total"] >= 1 and d["items"][0]["工单编号"] == "BLD-BH64-06", d.get("total"))
st, d = call("GET", "/api/makeup_order/1")
check("alias makeup_order 详情 id=1", st == 200 and d["工单编号"] == "BLD-BH64-06", d.get("detail"))
st, d = call("GET", "/api/instrument_correction?size=200")
check("instrument_correction 通用列表", st == 200 and d["items"][0]["更正编号"] == "YJZ-BH64-R6-01")
st, d = call("GET", "/api/final_hole_application?size=200")
check("final_hole_application 通用列表", st == 200 and d["items"][0]["申请编号"] == "ZHK-BH64-ORIG-01")
st, d = call("GET", "/api/final_hole_receipt?size=200")
check("final_hole_receipt 初始为空列表", st == 200 and d["total"] == 0)
st, d = call("GET", "/api/run_release?size=200")
check("run_release 初始为空列表", st == 200 and d["total"] == 0)

print("=== 通用动作：领取（种子已由小王领取，幂等）===")
st, d = action("supplement_order", 1, "领取")
check("通用领取 ok", d["ok"] and d["entry"]["status"] == "已领取", d.get("message"))

print("=== 通用动作：交付材料 / 交班 / 接手 ===")
st, d = action("supplement_order", 1, "交付材料")
check("通用交付材料 ok", d["ok"] and any(m.get("log_id") == 106 for m in d["entry"]["materials"]), d.get("message"))
st, d = action("supplement_order", 1, "交班交接")
check("通用交班交接 → 已交接", d["ok"] and d["entry"]["status"] == "已交接", d.get("message"))
st, d = action("supplement_order", 1, "接手签收")
check("通用接手签收 → 已接手", d["ok"] and d["entry"]["status"] == "已接手" and d["entry"]["接手人"] == "接班人", d.get("message"))

print("=== 跨孔日志通过通用 drilling 验收动作也不能结 BH64 单 ===")
st, d = action("drilling_log", 206, "验收通过")
check("BH65 第六回次日志 206 无 BH64 工单关联 → 拒绝",
      d["ok"] is False and "没有关联补录工作单" in d["message"], d)
st, d = call("GET", "/api/drilling_log/206")
check("BH65 日志 206 未被改动（仍已审阅）", d["status"] == "已审阅", d.get("status"))

print("=== 通用 drilling_log 验收动作验收 BH64 日志 106 ===")
st, d = action("drilling_log", 106, "验收通过")
check("drilling_log/106 验收通过 ok", d["ok"] and d["entry"]["status"] == "已验收"
      and d["entry"].get("验收凭据", "").startswith("YS-PZ-BH64-R06-"), d.get("message"))
cred = d["entry"]["验收凭据"]
st, d = call("GET", "/api/supplement_order/1")
check("工单同步为已验收且唯一完工", d["status"] == "已验收" and d["completion"]["credential_no"] == cred, d.get("status"))
st, d = call("GET", "/api/run_release?size=200")
check("生成 1 条待送达放行", d["total"] == 1 and d["items"][0]["status"] == "待送达", d["total"])
release_id = d["items"][0]["id"]

print("=== 通用 run_release 送达 ===")
st, d = action("run_release", release_id, "送达")
check("放行通用动作送达", d["ok"] and d["entry"]["status"] == "已送达", d.get("message"))

print("=== 通用 final_hole_application 提交终孔（更正仍待复核）===")
st, d = action("final_hole_application", 1, "提交终孔")
check("终孔 ok", d["ok"], d.get("message"))
rcp = d["entry"]
check("回执编号 FHR-BH64", str(rcp.get("回执编号", "")).startswith("FHR-BH64-"), rcp.get("回执编号"))
a6 = next(a for a in rcp["采用补录回次"] if a["run_no"] == 6)
check("回执采用日志 106", a6["实际采用日志"]["log_id"] == 106 and a6["验收凭据"] == cred)
check("回执显示更正待复核", rcp["更正仍待复核"] is True and "YJZ-BH64-R6-01" in rcp["待复核更正"])

print("=== 重复通用终孔动作 → 同一回执 ===")
st, d2 = action("final_hole_application", 1, "提交终孔")
check("重复提交 ok 且 entry 为同一回执", d2["ok"] and d2["entry"]["回执编号"] == rcp["回执编号"], d2.get("message"))
st, d = call("GET", "/api/final_hole_receipt?size=200")
check("回执总数仍为 1", d["total"] == 1, d["total"])

print("=== 通用 instrument_correction 核准；原回执冻结 ===")
st, d = action("instrument_correction", 1, "核准更正")
check("更正核准 ok", d["ok"] and d["entry"]["复核状态"] == "已核准", d.get("message"))
st, d = call("GET", "/api/final_hole_receipt?size=200")
rcp_now = d["items"][0]
cnow = next(c for c in rcp_now["仪表更正快照"] if c["更正编号"] == "YJZ-BH64-R6-01")
check("原回执更正快照仍待复核（不被替换）", cnow["复核状态"] == "待复核")
a6_now = next(a for a in rcp_now["采用补录回次"] if a["run_no"] == 6)
check("原回执第六回次仍采用 106/2.40m", a6_now["实际采用日志"]["log_id"] == 106
      and a6_now["日志快照"]["进尺深度"] == "2.40m")

print("=== 通用 borehole_record 确认终孔也幂等复用 ===")
st, d = action("borehole_record", 101, "确认终孔")
check("钻孔通用确认终孔 ok 且消息含同一回执", d["ok"] and rcp["回执编号"] in d["message"], d.get("message"))
st, d = call("GET", "/api/borehole_record/101")
check("BH64 已终孔", d["status"] == "已终孔" and d.get("final_receipt_no") == rcp["回执编号"])

print("=== 重置收尾 ===")
st, d = call("POST", "/api/supplement/scenario/reset")
check("reset ok", d.get("ok"), d)
st, d = call("GET", "/api/final_hole_receipt?size=200")
check("重置后回执清空", d["total"] == 0)
st, d = call("GET", "/api/supplement_order/1")
check("重置后工单回到已领取无完工", d["status"] == "已领取" and not d.get("completion"))

print(f"\n{'='*56}\n通用接口驱动结果：PASS={PASS} FAIL={FAIL}")
sys.exit(1 if FAIL else 0)
