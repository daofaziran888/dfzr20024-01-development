"""专家鉴定领域服务：日期验证，关联古籍。"""
from __future__ import annotations
from datetime import datetime
from typing import Any

from app.services.base import BaseModuleService
from app.store import store


class ExpertService(BaseModuleService):
    MODULE = "expert"
    ENTITY = "鉴定单"
    OPERATION_TERM = "提交确认"
    ACTION_HOLD = None
    LIST_FIELDS = ["古籍编号", "鉴定领域", "指派专家", "指派日期", "鉴定结论", "完成日期", "协调员"]
    REQUIRED_FIELDS = ["古籍编号", "鉴定领域", "指派专家"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"提交确认": "待确认", "提交鉴定单": "已确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回记录"]

    def _create_entry(self, values: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str]]:
        missing = [
            field for field in self.REQUIRED_FIELDS
            if not str(values.get(field) or "").strip()
        ]
        if missing:
            return None, missing
        # 验证指派日期不是未来
        assign_date = str(values.get("指派日期", "")).strip()
        if assign_date:
            try:
                ad = datetime.strptime(assign_date, "%Y-%m-%d")
                if ad > datetime.now():
                    return None, [f"指派日期 {assign_date} 不能晚于今天"]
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