"""物探测试领域服务：跨模块约束 — 测试以钻孔为基准，物探结果联动承载力分析。"""
from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService
from app.store import store


class SeismicSurveyService(BaseModuleService):
    MODULE = "seismic_survey"
    ENTITY = "物探数据"
    OPERATION_TERM = "上传数据"
    ACTION_HOLD = None
    LIST_FIELDS = ["测线编号", "测试方法", "测线长度", "采集参数", "原始数据", "处理人", "测试日期", "备注说明"]
    REQUIRED_FIELDS = ["测线编号", "测试方法", "测线长度"]
    STATUS_ORDER = ["待采集", "已采集", "已处理", "异常测线"]
    ACTION_RULES = {"上传数据": "已采集", "处理数据": "已处理", "标记异常": "异常测线"}
    NEGATIVE_ACTIONS = []

    def _check_cross_constraint(
        self, entry: dict[str, Any], action: str, target: str
    ) -> str | None:
        """处理数据前需有设备处于标定有效状态。"""
        if action == "处理数据":
            equip_rows = store.rows("equipment_calib")
            valid = any(
                r.get("status") == "已标定" and not r.get("abnormal")
                for r in equip_rows
            )
            if not valid and equip_rows:
                return f"cross_constraint_seismic_no_valid_equipment"
        return None

    def get_seismic_lines_summary(self) -> dict[str, Any]:
        """获取物探测线汇总。"""
        rows = store.rows(self.MODULE)
        methods = {}
        for r in rows:
            method = r.get("测试方法", "未知")
            if method not in methods:
                methods[method] = {"count": 0, "total_length": 0.0}
            methods[method]["count"] += 1
            try:
                length = float(str(r.get("测线长度", "0")).replace("m", "").replace("km", "").strip())
                methods[method]["total_length"] += length
            except (ValueError, TypeError):
                continue
        return {
            "total_lines": len(rows),
            "completed": sum(1 for r in rows if r.get("status") == "已处理"),
            "abnormal": sum(1 for r in rows if r.get("abnormal")),
            "by_method": methods,
        }