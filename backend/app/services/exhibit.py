"""展览策划领域服务：开展日期/结束日期验证。"""
from __future__ import annotations
from datetime import datetime
from typing import Any

from app.services.base import BaseModuleService
from app.store import store


class ExhibitService(BaseModuleService):
    MODULE = "exhibit"
    ENTITY = "展览活动"
    OPERATION_TERM = "提交确认"
    ACTION_HOLD = None
    LIST_FIELDS = ["展览主题", "展品数量", "开展日期", "结束日期", "场地", "策展人", "状态"]
    REQUIRED_FIELDS = ["展览主题", "展品数量", "开展日期"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"提交确认": "待确认", "提交展览活动": "已确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回记录"]

    def _create_entry(self, values: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str]]:
        missing = [
            field for field in self.REQUIRED_FIELDS
            if not str(values.get(field) or "").strip()
        ]
        if missing:
            return None, missing
        start = str(values.get("开展日期", "")).strip()
        end = str(values.get("结束日期", "")).strip()
        if start and end:
            try:
                sd = datetime.strptime(start, "%Y-%m-%d")
                ed = datetime.strptime(end, "%Y-%m-%d")
                if ed < sd:
                    return None, [f"结束日期 {end} 早于开展日期 {start}"]
            except ValueError:
                pass
        rows = store.rows(self.MODULE)
        entry = {"id": max((int(row.get("id", 0)) for row in rows), default=0) + 1}
        entry.update({field: values.get(field) for field in self.LIST_FIELDS})
        entry["status"] = self.STATUS_ORDER[0]
        entry["pending"] = True
        entry["abnormal"] = False
        rows.append(entry)
        return entry, []