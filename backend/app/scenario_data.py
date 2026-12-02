"""补录工作单场景的 canonical 示例数据。

故事主线（2026-12-02 夜班交班）：
  * BH64 第六回次（run_no=6）钻探日志被退回补充，缺口派生成补录工作单
    BLD-BH64-06，夜班小王已领取；
  * 第六回次夜班原始钻进记录 DRIL-BH64-R06 随工单交班给接班人；
  * 同孔同回次有双方签署的仪表更正 YJZ-BH64-R6-01（待复核）；
  * 邻孔 BH65 也有已验收的第六回次 DRIL-BH65-R06，用于验证
    “其他孔同号回次不能结掉本孔工作单”；
  * 班长持有 BH64 原终孔申请 ZHK-BH64-ORIG-01，凭同一申请反复提交/重试。

所有场景行使用 id >= 100（新模块自身从 1 开始），reset 时可与通用示例
（id 1..3）区分。每次调用 builder 都返回全新 dict/list，保证重复重置后
状态干净、时间线不串。
"""
from __future__ import annotations

from copy import deepcopy
from typing import Any

STORY_DATE = "2026-12-02"

# ---------------------------------------------------------------------------
# 通用模块中追加的场景行（project_register / borehole_record / ...）
# ---------------------------------------------------------------------------

PROJECT_EXTRA: list[dict[str, Any]] = [
    {
        "id": 101,
        "status": "勘察中",
        "pending": False,
        "abnormal": False,
        "项目编号": "PROJ-BH64",
        "项目名称": "滨江大道岩土勘察项目",
        "工程地点": "滨江大道 K1+200 标段",
        "勘察阶段": "详勘",
        "建设单位": "滨江城市建设投资有限公司",
        "项目负责人": "周工",
        "登记日期": "2026-11-20",
        "备注说明": "BH64、BH65 为本项目相邻勘察孔。",
        "scenario": "supplement_order",
    }
]

BOREHOLE_EXTRA: list[dict[str, Any]] = [
    {
        "id": 101,
        "status": "钻进中",
        "pending": True,
        "abnormal": False,
        "钻孔编号": "BH64",
        "所属项目": "滨江大道岩土勘察项目",
        "钻孔深度": "42.00m",
        "孔口标高": "12.35m",
        "地下水水位": "3.20m",
        "钻探日期": "2026-11-28",
        "钻机型号": "XY-1000 液压钻机",
        "备注说明": "第六回次被退回补充，补录工单 BLD-BH64-06；终孔须按已验收回次读取材料。",
        "scenario": "supplement_order",
    },
    {
        "id": 102,
        "status": "钻进中",
        "pending": True,
        "abnormal": False,
        "钻孔编号": "BH65",
        "所属项目": "滨江大道岩土勘察项目",
        "钻孔深度": "36.00m",
        "孔口标高": "12.10m",
        "地下水水位": "3.45m",
        "钻探日期": "2026-11-30",
        "钻机型号": "XY-600 钻机",
        "备注说明": "邻孔；其第六回次已正常验收，用于回次号跨孔隔离核对。",
        "scenario": "supplement_order",
    },
]

STRATUM_EXTRA: list[dict[str, Any]] = [
    {
        "id": 101,
        "status": "已复核",
        "pending": False,
        "abnormal": False,
        "所属钻孔": "BH64",
        "层序编号": "BH64-STR-01",
        "层底深度": "3.00m",
        "岩土名称": "素填土",
        "颜色描述": "黄褐色，松散",
        "包含物": "少量碎石、植物根系",
        "记录人": "陈工程师",
        "备注说明": "0.00-3.00m",
        "scenario": "supplement_order",
    },
    {
        "id": 102,
        "status": "已复核",
        "pending": False,
        "abnormal": False,
        "所属钻孔": "BH64",
        "层序编号": "BH64-STR-02",
        "层底深度": "9.20m",
        "岩土名称": "粉质粘土",
        "颜色描述": "灰褐色，可塑",
        "包含物": "含铁锰结核",
        "记录人": "陈工程师",
        "备注说明": "3.00-9.20m",
        "scenario": "supplement_order",
    },
    {
        "id": 103,
        "status": "已划分",
        "pending": True,
        "abnormal": False,
        "所属钻孔": "BH64",
        "层序编号": "BH64-STR-03",
        "层底深度": "17.70m",
        "岩土名称": "粘土",
        "颜色描述": "棕黄色，硬塑",
        "包含物": "局部夹粉砂薄层",
        "记录人": "陈工程师",
        "备注说明": "9.20-17.70m，与第六回次深度段对应。",
        "scenario": "supplement_order",
    },
]

SOIL_SAMPLE_EXTRA: list[dict[str, Any]] = [
    {
        "id": 101,
        "status": "已送检",
        "pending": False,
        "abnormal": False,
        "样品编号": "BH64-S-01",
        "取样钻孔": "BH64",
        "取样深度": "5.60m",
        "样品类型": "原状土样",
        "取样方法": "薄壁取土器",
        "取样人": "小王",
        "取样日期": "2026-11-29",
        "备注说明": "粉质粘土",
        "scenario": "supplement_order",
    },
    {
        "id": 102,
        "status": "已取样",
        "pending": True,
        "abnormal": False,
        "样品编号": "BH64-S-06",
        "取样钻孔": "BH64",
        "取样深度": "16.20m",
        "样品类型": "原状土样",
        "取样方法": "活塞取土器",
        "取样人": "小王",
        "取样日期": "2026-12-02",
        "备注说明": "第六回次深度段粘土样，随夜班原始记录一并交班。",
        "scenario": "supplement_order",
    },
]


def _accepted_credential(bh: str, run_no: int, day: str, by: str) -> dict[str, Any]:
    return {
        "credential_no": f"YS-PZ-{bh}-R{run_no:02d}-{day.replace('-', '')}",
        "accepted_at": f"{day} 08:{10 + run_no:02d}",
        "accepted_by": by,
        "via": "常规审阅验收",
    }


def _log_row(
    *,
    row_id: int,
    bh: str,
    run_no: int,
    run_name: str,
    depth_from: str,
    depth_to: str,
    footage: str,
    recovery: str,
    recorder: str,
    recorded_at: str,
    status: str,
    anomaly: str = "无明显钻进异常",
    remark: str = "",
    acceptance: dict[str, Any] | None = None,
    pending: bool | None = None,
    abnormal: bool = False,
) -> dict[str, Any]:
    return {
        "id": row_id,
        "status": status,
        "pending": pending if pending is not None else status not in ("已审阅", "已验收"),
        "abnormal": abnormal,
        "钻孔编号": bh,
        "日志编号": f"DRIL-{bh}-R{run_no:02d}",
        "钻进回次": run_name,
        "run_no": run_no,
        "孔深起": depth_from,
        "孔深止": depth_to,
        "进尺深度": footage,
        "岩芯采取率": recovery,
        "钻进异常": anomaly,
        "记录人": recorder,
        "记录时间": recorded_at,
        "备注说明": remark,
        **({"acceptance": acceptance} if acceptance else {}),
        "scenario": "supplement_order",
    }


def drilling_log_extra_rows() -> list[dict[str, Any]]:
    """BH64 第一~第六回次 + BH65 第一~第六回次。"""
    rows: list[dict[str, Any]] = []
    # ---- BH64：前五回次已审阅验收，第六回次被退回补充 ----
    bh64_runs = [
        (1, "第一回次", "0.00m", "3.00m", "3.00m", "92%", "2026-11-28 22:40", "小王（夜班）"),
        (2, "第二回次", "3.00m", "6.00m", "3.00m", "90%", "2026-11-29 00:15", "小王（夜班）"),
        (3, "第三回次", "6.00m", "9.20m", "3.20m", "88%", "2026-11-29 02:05", "小王（夜班）"),
        (4, "第四回次", "9.20m", "12.20m", "3.00m", "91%", "2026-11-29 04:10", "小王（夜班）"),
        (5, "第五回次", "12.20m", "15.30m", "3.10m", "89%", "2026-12-01 23:50", "小王（夜班）"),
    ]
    for run_no, name, d_from, d_to, foot, rec, ts, who in bh64_runs:
        day = ts[:10]
        rows.append(
            _log_row(
                row_id=100 + run_no,
                bh="BH64",
                run_no=run_no,
                run_name=name,
                depth_from=d_from,
                depth_to=d_to,
                footage=foot,
                recovery=rec,
                recorder=who,
                recorded_at=ts,
                status="已审阅",
                remark=f"BH64 {name}，资料齐全。",
                acceptance=_accepted_credential("BH64", run_no, day, "班长"),
            )
        )
    # 第六回次：夜班原始记录，被退回补充（故事起点）
    rows.append(
        _log_row(
            row_id=106,
            bh="BH64",
            run_no=6,
            run_name="第六回次",
            depth_from="15.30m",
            depth_to="17.70m",
            footage="2.40m",
            recovery="86%",
            recorder="小王（夜班）",
            recorded_at="2026-12-02 04:12",
            status="需补充",
            anomaly="孔深计数仪表夜间零点漂移，读数待仪表更正核对",
            remark=(
                "BH64第六回次夜班钻进原始记录。2026-12-02 06:05 被班长退回补充："
                "回次缺口待补录，孔深仪表读数须与双方签署的仪表更正 YJZ-BH64-R6-01 核对。"
                "交班时本原始记录随补录工单 BLD-BH64-06 移交接班人。"
            ),
            pending=True,
        )
    )
    # ---- BH65：六个回次均已验收，第六回次是跨孔同号陷阱 ----
    bh65_runs = [
        (1, "第一回次", "0.00m", "2.80m", "2.80m", "93%", "2026-11-30 22:30", "老李（夜班）"),
        (2, "第二回次", "2.80m", "5.60m", "2.80m", "91%", "2026-12-01 00:20", "老李（夜班）"),
        (3, "第三回次", "5.60m", "8.40m", "2.80m", "90%", "2026-12-01 02:00", "老李（夜班）"),
        (4, "第四回次", "8.40m", "11.20m", "2.80m", "88%", "2026-12-01 03:50", "老李（夜班）"),
        (5, "第五回次", "11.20m", "14.00m", "2.80m", "92%", "2026-12-02 05:40", "老李（夜班）"),
        (6, "第六回次", "14.00m", "16.80m", "2.80m", "90%", "2026-12-02 05:55", "老李（夜班）"),
    ]
    for run_no, name, d_from, d_to, foot, rec, ts, who in bh65_runs:
        day = ts[:10]
        rows.append(
            _log_row(
                row_id=200 + run_no,
                bh="BH65",
                run_no=run_no,
                run_name=name,
                depth_from=d_from,
                depth_to=d_to,
                footage=foot,
                recovery=rec,
                recorder=who,
                recorded_at=ts,
                status="已审阅",
                remark=f"BH65 {name} 已正常验收（邻孔同号回次，不得用于结 BH64 的工单）。",
                acceptance=_accepted_credential("BH65", run_no, day, "班长"),
            )
        )
    return rows


# ---------------------------------------------------------------------------
# 新增业务模块的初始行
# ---------------------------------------------------------------------------

def supplement_order_rows() -> list[dict[str, Any]]:
    """补录工作单：BH64 第六回次，小王已领取（故事开始状态）。"""
    return [
        {
            "id": 1,
            "status": "已领取",
            "pending": True,
            "abnormal": False,
            "工单编号": "BLD-BH64-06",
            "钻孔编号": "BH64",
            "run_no": 6,
            "回次": "第六回次",
            "回次名称": "第六回次",
            "缺口类型": "钻探日志退回补充",
            "缺口说明": "BH64 第六回次日志 DRIL-BH64-R06 被退回补充，回次缺口未闭合。",
            "来源日志ID": 106,
            "来源日志编号": "DRIL-BH64-R06",
            "派单人": "班长",
            "派单时间": "2026-12-02 06:20",
            "派单原因": (
                "班长在钻孔资料视图核对回次缺口时发现 BH64 第六回次被退回补充，"
                "现有日志不足以支撑终孔；直接派生补录工作单，要求按本孔具体回次补齐并验收。"
            ),
            "领取人": "小王",
            "领取班组": "夜班",
            "领取时间": "2026-12-02 06:30",
            "领取原因": "夜班记录人小王认领本单；第六回次夜班原始钻进记录已生成，可继续交付。",
            "交班人": "",
            "交班时间": "",
            "接手人": "",
            "接手时间": "",
            "correction_id": 1,
            "关联更正编号": "YJZ-BH64-R6-01",
            "materials": [],
            "events": [
                {
                    "seq": 1,
                    "at": "2026-12-02 06:20:00",
                    "type": "派单",
                    "actor": "班长",
                    "action": "dispatch",
                    "reason": "BH64第六回次被退回补充，从钻孔资料回次缺口直接派补录工作单。",
                    "detail": "工单 BLD-BH64-06 绑定 BH64 / 第六回次 / 原日志 DRIL-BH64-R06。",
                },
                {
                    "seq": 2,
                    "at": "2026-12-02 06:30:00",
                    "type": "领取",
                    "actor": "小王",
                    "action": "claim",
                    "reason": "夜班小王领取补录工作单，准备提交第六回次补录材料。",
                    "detail": "领取班组：夜班；已有第六回次夜班原始钻进记录可供交付。",
                },
            ],
            "completion": None,
            "accepted_at": "",
            "accepted_by": "",
            "adopted_log_id": None,
            "adopted_log_no": "",
            "correction_warning": "",
            "备注说明": (
                "每条补录只对应本孔一个具体回次；其他孔同号回次不能结掉本单。"
                "领取与交接后同一缺口只允许一条有效完工记录。"
            ),
        }
    ]


def instrument_correction_rows() -> list[dict[str, Any]]:
    """仪表更正凭证：同孔同回次、双方已签、待复核。"""
    return [
        {
            "id": 1,
            "status": "待复核",
            "pending": True,
            "abnormal": False,
            "更正编号": "YJZ-BH64-R6-01",
            "凭证类型": "仪表更正凭证",
            "钻孔编号": "BH64",
            "run_no": 6,
            "回次名称": "第六回次",
            "关联工单": "BLD-BH64-06",
            "order_id": 1,
            "来源日志ID": 106,
            "来源日志编号": "DRIL-BH64-R06",
            "仪器编号": "YQ-JK-06",
            "仪器名称": "钻机孔深计数仪表",
            "更正原因": (
                "夜班第六回次孔深计数仪表零点漂移，计数器止读数与钢卷尺复核相差 0.12m；"
                "夜班小王与接班人在同孔同回次现场共同核对仪表读数，双方签署本更正凭证，"
                "用于查清更正值与夜班原始记录的差异。"
            ),
            "更正前值": "孔深止 17.70m / 本回次进尺 2.40m",
            "更正后值": "孔深止 17.58m / 本回次进尺 2.28m",
            "差异说明": "孔深止读数 -0.12m，本回次进尺 -0.12m；孔深起读数 15.30m 一致。",
            "差异明细": [
                {"item": "孔深起读数", "夜班记录": "15.30m", "仪表更正": "15.30m", "差异": "0.00m"},
                {"item": "孔深止读数", "夜班记录": "17.70m", "仪表更正": "17.58m", "差异": "-0.12m"},
                {"item": "本回次进尺", "夜班记录": "2.40m", "仪表更正": "2.28m", "差异": "-0.12m"},
            ],
            "签署人": "小王（夜班）、接班人（白班）",
            "签署状态": "双方已签",
            "签署时间": "2026-12-02 07:25:00",
            "复核状态": "待复核",
            "复核人": "",
            "核准时间": "",
            "备注说明": "更正复核核准后可供后续办理使用；不自动替换已签发终孔回执采用的日志。",
        }
    ]


def run_release_rows() -> list[dict[str, Any]]:
    """回次放行记录：验收后生成，默认尚未送达钻孔资料（模拟放行延迟）。"""
    return []


def final_hole_application_rows() -> list[dict[str, Any]]:
    """班长的原终孔申请：同一申请贯穿两种核对场景与断线重试。"""
    return [
        {
            "id": 1,
            "status": "待提交",
            "pending": True,
            "abnormal": False,
            "申请编号": "ZHK-BH64-ORIG-01",
            "幂等键": "FH:BH64:ORIGINAL:001",
            "钻孔编号": "BH64",
            "申请人": "班长",
            "申请入口": "钻孔记录详情-确认终孔",
            "申请事由": "BH64 各回次已钻进并形成日志，第六回次补录工单办理中，凭原申请继续确认终孔。",
            "创建时间": "2026-12-02 07:40:00",
            "申请状态": "待提交",
            "attempts": [],
            "receipt_no": "",
            "receipt_id": None,
            "备注说明": (
                "这是班长使用的原终孔申请；终孔响应断开后从钻孔详情重新打开原工单并重试，"
                "仍复用本申请与幂等键，不得产生额外回执或完工。"
            ),
        }
    ]


def final_hole_receipt_rows() -> list[dict[str, Any]]:
    return []


# 合并进既有 18 个通用模块的场景追加行
SCENARIO_EXTRA_ROWS: dict[str, list[dict[str, Any]]] = {
    "project_register": PROJECT_EXTRA,
    "borehole_record": BOREHOLE_EXTRA,
    "stratum_layer": STRATUM_EXTRA,
    "soil_sample": SOIL_SAMPLE_EXTRA,
    "drilling_log": drilling_log_extra_rows(),
}

# 全新业务模块的初始行
SCENARIO_NEW_MODULES: dict[str, list[dict[str, Any]]] = {
    "supplement_order": supplement_order_rows(),
    "instrument_correction": instrument_correction_rows(),
    "run_release": run_release_rows(),
    "final_hole_application": final_hole_application_rows(),
    "final_hole_receipt": final_hole_receipt_rows(),
}

# reset 时整体重建的模块
SCENARIO_REPLACED_MODULES: list[str] = list(SCENARIO_NEW_MODULES.keys())
# reset 时保留 id<100 的通用示例行、替换场景行的模块
SCENARIO_MERGED_MODULES: list[str] = list(SCENARIO_EXTRA_ROWS.keys())

ALL_SCENARIO_MODULES: list[str] = [*SCENARIO_REPLACED_MODULES, *SCENARIO_MERGED_MODULES]


def fresh_new_module_rows(module: str) -> list[dict[str, Any]]:
    """返回某新模块的全新初始行（深拷贝，避免调用方污染常量）。"""
    return deepcopy(SCENARIO_NEW_MODULES[module])


def fresh_extra_rows(module: str) -> list[dict[str, Any]]:
    return deepcopy(SCENARIO_EXTRA_ROWS[module])
