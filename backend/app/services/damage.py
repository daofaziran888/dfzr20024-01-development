"""损坏报告领域服务：紧急程度自动关联修复工序。"""
from __future__ import annotations
from typing import Any

from app.services.base import BaseModuleService
from app.store import store


class DamageService(BaseModuleService):
    MODULE = "damage"
    ENTITY = "损坏记录"
    OPERATION_TERM = "提交确认"
    ACTION_HOLD = None
    LIST_FIELDS = ["古籍编号", "损坏类型", "发现日期", "发现人", "紧急程度", "处理措施", "修复状态"]
    REQUIRED_FIELDS = ["古籍编号", "损坏类型", "发现日期"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"提交确认": "待确认", "提交损坏记录": "已确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回记录"]

    def domain_snapshot(self) -> dict[str, Any]:
        rows = store.rows(self.MODULE)
        by_status = {
            status: sum(1 for row in rows if row.get("status") == status)
            for status in self.STATUS_ORDER
        }
        # 紧急程度分布
        urgency = {"高": 0, "中": 0, "低": 0}
        for r in rows:
            level = str(r.get("紧急程度", "")).strip()
            if level in urgency:
                urgency[level] += 1
        return {
            "module": self.MODULE, "entity": self.ENTITY,
            "artifact": f"{self.ENTITY}状态记录", "count": len(rows),
            "by_status": by_status, "abnormal": sum(1 for r in rows if r.get("abnormal")),
            "urgency_distribution": urgency,
        }