"""温湿度监控领域服务：温度/湿度范围验证，关联库房管理。"""
from __future__ import annotations
from typing import Any

from app.services.base import BaseModuleService
from app.store import store


class TempMonitorService(BaseModuleService):
    MODULE = "temp_monitor"
    ENTITY = "环境数据"
    OPERATION_TERM = "提交确认"
    ACTION_HOLD = None
    LIST_FIELDS = ["库房编号", "记录时间", "温度", "湿度", "设备编号", "是否异常", "处置措施"]
    REQUIRED_FIELDS = ["库房编号", "记录时间", "温度", "湿度"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"提交确认": "待确认", "提交环境数据": "已确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回记录"]

    def _create_entry(self, values: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str]]:
        missing = [
            field for field in self.REQUIRED_FIELDS
            if not str(values.get(field) or "").strip()
        ]
        if missing:
            return None, missing

        temp_str = str(values.get("温度", "")).strip().rstrip("℃")
        try:
            temp = float(temp_str)
            if temp < -10 or temp > 60:
                return None, [f"温度 {temp_str}℃ 超出合理范围，请输入-10~60℃之间的值"]
        except ValueError:
            return None, [f"温度 '{temp_str}' 不是有效数值"]

        hum_str = str(values.get("湿度", "")).strip().rstrip("%RH").rstrip("%")
        try:
            hum = float(hum_str)
            if hum < 0 or hum > 100:
                return None, [f"湿度 {hum_str}% 超出合理范围，请输入0~100之间的值"]
        except ValueError:
            return None, [f"湿度 '{hum_str}' 不是有效数值"]

        # 自动判定是否异常：温度超过16-24℃或湿度超过40-60%RH范围
        is_abnormal = False
        if temp < 16 or temp > 24 or hum < 40 or hum > 60:
            is_abnormal = True
            if not values.get("是否异常"):
                values["是否异常"] = "是"
            if not values.get("处置措施"):
                values["处置措施"] = f"环境超标：温度{temp}℃/湿度{hum}%"

        rows = store.rows(self.MODULE)
        entry = {"id": max((int(row.get("id", 0)) for row in rows), default=0) + 1}
        entry.update({field: values.get(field) for field in self.LIST_FIELDS})
        entry["status"] = self.STATUS_ORDER[0]
        entry["pending"] = True
        entry["abnormal"] = is_abnormal
        rows.append(entry)
        return entry, []

    def domain_snapshot(self) -> dict[str, Any]:
        rows = store.rows(self.MODULE)
        by_status = {
            status: sum(1 for row in rows if row.get("status") == status)
            for status in self.STATUS_ORDER
        }
        storage_rows = store.rows("storage")
        return {
            "module": self.MODULE, "entity": self.ENTITY,
            "artifact": f"{self.ENTITY}状态记录", "count": len(rows),
            "by_status": by_status, "abnormal": sum(1 for r in rows if r.get("abnormal")),
            "related_storage": len(storage_rows),
        }