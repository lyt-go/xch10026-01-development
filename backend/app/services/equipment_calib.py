"""仪器标定领域服务：跨模块约束 — 标定状态影响 in_situ_test/lab_test/drilling_log 操作。"""
from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService
from app.store import store


class EquipmentCalibService(BaseModuleService):
    MODULE = "equipment_calib"
    ENTITY = "标定记录"
    OPERATION_TERM = "确认标定"
    ACTION_HOLD = None
    LIST_FIELDS = ["仪器名称", "仪器编号", "标定日期", "标定结果", "有效期至", "标定人", "标定机构", "备注说明"]
    REQUIRED_FIELDS = ["仪器名称", "仪器编号", "标定日期"]
    STATUS_ORDER = ["待标定", "已标定", "已过期", "不合格"]
    ACTION_RULES = {"确认标定": "已标定", "标记过期": "已过期", "停用设备": "不合格"}
    NEGATIVE_ACTIONS = ["停用设备"]

    def _propagate_status_change(
        self, entry: dict[str, Any], action: str, target: str
    ) -> None:
        """设备停用时，联动所有依赖该设备的模块标记异常。"""
        if action != "停用设备":
            return
        affected_modules = ["in_situ_test", "lab_test", "drilling_log"]
        for mod_key in affected_modules:
            with store.edit(mod_key):
                mod_rows = store.rows(mod_key)
                for row in mod_rows:
                    if row.get("pending"):
                        row["abnormal"] = True

    def get_valid_equipment(self) -> list[dict[str, Any]]:
        """获取所有有效标定的设备（供其他模块检查）。"""
        rows = store.rows(self.MODULE)
        return [
            r for r in rows
            if r.get("status") == "已标定" and not r.get("abnormal")
        ]

    def check_equipment_readiness(self) -> dict[str, Any]:
        """检查设备就绪状态，供工作台看板展示。"""
        rows = store.rows(self.MODULE)
        total = len(rows)
        valid = sum(1 for r in rows if r.get("status") == "已标定" and not r.get("abnormal"))
        expired = sum(1 for r in rows if r.get("status") == "已过期")
        abnormal = sum(1 for r in rows if r.get("abnormal"))
        return {
            "total_equipment": total,
            "valid": valid,
            "expired": expired,
            "abnormal": abnormal,
            "readiness_pct": round(valid / total * 100, 1) if total else 0,
            "can_operate": valid > 0,
        }