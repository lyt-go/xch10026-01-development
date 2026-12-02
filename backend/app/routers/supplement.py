"""补录工作单场景路由：回次缺口台账、工单状态机、仪表更正、放行、原终孔申请。

所有业务校验失败统一返回 HTTP 200 + {"ok": False, "code", "message", ...}，
与通用动作接口 ActionResult 的约定保持一致，便于前端和脚本按 ok 判定。
"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Body, HTTPException

from app.services.supplement import ScenarioError, workflow

router = APIRouter(prefix="/api", tags=["补录工作单-回次缺口闭环"])


def _fail(exc: ScenarioError) -> dict[str, Any]:
    return {"ok": False, "code": exc.code, "message": exc.message, **exc.extra}


# ---------------- 回次缺口 / 钻孔资料视图 ----------------

@router.get("/supplement/boreholes/{bh_no}/materials",
            summary="钻孔资料视图：按回次列出待补缺口、工单、验收与放行状态")
def borehole_materials(bh_no: str) -> dict[str, Any]:
    try:
        return {"ok": True, **workflow.borehole_materials(bh_no)}
    except ScenarioError as exc:
        raise HTTPException(status_code=404, detail=exc.message) from exc


@router.get("/supplement/drilling-logs/{log_id}/original-order",
            summary="钻探日志详情：查该回次关联的原补录工单")
def original_order_for_log(log_id: int) -> dict[str, Any]:
    try:
        return {"ok": True, **workflow.original_order_for_log(log_id)}
    except ScenarioError as exc:
        raise HTTPException(status_code=404, detail=exc.message) from exc


@router.get("/supplement/scenario/state",
            summary="补录场景全量快照（BH64/BH65 台账与各模块记录）")
def scenario_state() -> dict[str, Any]:
    return {"ok": True, **workflow.scenario_state()}


@router.post("/supplement/scenario/reset",
             summary="重置 BH64 第六回次故事到初始状态（用于两条分支重复核对）")
def scenario_reset() -> dict[str, Any]:
    return workflow.reset_scenario()


# ---------------- 补录工作单 ----------------

@router.get("/supplement/orders/{order_id}",
            summary="补录工作单详情：原领取、交接、接手、更正原因与完整时间线")
def order_detail(order_id: int) -> dict[str, Any]:
    try:
        return {"ok": True, "order": workflow.order_detail(order_id)}
    except ScenarioError as exc:
        raise HTTPException(status_code=404, detail=exc.message) from exc


@router.post("/supplement/orders/dispatch",
              summary="从钻孔资料回次缺口派补录工作单（绑定本孔具体回次）")
def dispatch_order(payload: dict[str, Any] = Body(default_factory=dict)) -> dict[str, Any]:
    try:
        return workflow.dispatch(payload)
    except ScenarioError as exc:
        return _fail(exc)


@router.post("/supplement/orders/{order_id}/claim",
             summary="现场人员领取补录工作单")
def claim_order(order_id: int, payload: dict[str, Any] = Body(default_factory=dict)) -> dict[str, Any]:
    try:
        return workflow.claim(order_id, payload)
    except ScenarioError as exc:
        return _fail(exc)


@router.post("/supplement/orders/{order_id}/deliver-material",
             summary="领取人继续交付已经生成的本回次原始材料")
def deliver_material(order_id: int, payload: dict[str, Any] = Body(default_factory=dict)) -> dict[str, Any]:
    try:
        return workflow.deliver_material(order_id, payload)
    except ScenarioError as exc:
        return _fail(exc)


@router.post("/supplement/orders/{order_id}/handover",
             summary="班次交接：原始钻进记录随工单交给接班人（交班生效）")
def handover_order(order_id: int, payload: dict[str, Any] = Body(default_factory=dict)) -> dict[str, Any]:
    try:
        return workflow.handover(order_id, payload)
    except ScenarioError as exc:
        return _fail(exc)


@router.post("/supplement/orders/{order_id}/receive",
             summary="接班人从原单接手：签收原始材料与仪表更正凭证")
def receive_order(order_id: int, payload: dict[str, Any] = Body(default_factory=dict)) -> dict[str, Any]:
    try:
        return workflow.receive(order_id, payload)
    except ScenarioError as exc:
        return _fail(exc)


@router.post("/supplement/orders/{order_id}/suspend",
             summary="挂起该回次：先核清仪表更正，再送验收")
def suspend_order(order_id: int, payload: dict[str, Any] = Body(default_factory=dict)) -> dict[str, Any]:
    try:
        return workflow.suspend(order_id, payload)
    except ScenarioError as exc:
        return _fail(exc)


@router.post("/supplement/orders/{order_id}/resume",
             summary="挂起核清后恢复办理")
def resume_order(order_id: int, payload: dict[str, Any] = Body(default_factory=dict)) -> dict[str, Any]:
    try:
        return workflow.resume(order_id, payload)
    except ScenarioError as exc:
        return _fail(exc)


@router.post("/supplement/orders/{order_id}/accept",
             summary="验收：只提交一份实际所用日志，生成唯一完工记录与验收凭据")
def accept_order(order_id: int, payload: dict[str, Any] = Body(default_factory=dict)) -> dict[str, Any]:
    try:
        return workflow.accept_order(order_id, payload)
    except ScenarioError as exc:
        return _fail(exc)


# ---------------- 仪表更正 ----------------

@router.post("/supplement/corrections",
             summary="登记同孔同回次的仪表更正凭证（双方签署）")
def register_correction(payload: dict[str, Any] = Body(default_factory=dict)) -> dict[str, Any]:
    try:
        return workflow.register_correction(payload)
    except ScenarioError as exc:
        return _fail(exc)


@router.post("/supplement/corrections/{correction_id}/approve",
             summary="仪表更正复核核准；核准后可供后续办理，不替换已签发回执")
def approve_correction(correction_id: int,
                       payload: dict[str, Any] = Body(default_factory=dict)) -> dict[str, Any]:
    try:
        return workflow.approve_correction(correction_id, payload)
    except ScenarioError as exc:
        return _fail(exc)


# ---------------- 回次放行送达 ----------------

@router.post("/supplement/releases/{release_id}/deliver",
             summary="把已验收回次的放行记录送达钻孔资料视图")
def deliver_release(release_id: int, payload: dict[str, Any] = Body(default_factory=dict)) -> dict[str, Any]:
    try:
        bh_no = payload.get("钻孔编号") if isinstance(payload, dict) else None
        return workflow.deliver_release(release_id=release_id, bh_no=bh_no)
    except ScenarioError as exc:
        return _fail(exc)


@router.post("/supplement/releases/deliver-all",
             summary="送达全部（或指定钻孔）待送达的回次放行")
def deliver_all_releases(payload: dict[str, Any] = Body(default_factory=dict)) -> dict[str, Any]:
    try:
        return workflow.deliver_release(
            release_id=None,
            bh_no=payload.get("钻孔编号") if isinstance(payload, dict) else None,
        )
    except ScenarioError as exc:
        return _fail(exc)


# ---------------- 终孔申请（原请求，幂等重试） ----------------

@router.post("/borehole/{bh_no}/final-hole",
             summary="班长用原终孔申请提交终孔：按已验收回次读取材料并签发可核对日志的回执")
def submit_final_hole(bh_no: str, payload: dict[str, Any] = Body(default_factory=dict)) -> dict[str, Any]:
    try:
        return workflow.submit_final_hole(bh_no, payload)
    except ScenarioError as exc:
        return _fail(exc)
