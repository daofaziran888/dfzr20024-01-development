"""释读记录领域服务：模糊匹配搜索，关联古籍。"""
from __future__ import annotations
from typing import Any

from app.services.base import BaseModuleService
from app.store import store


class TranscriptService(BaseModuleService):
    MODULE = "transcript"
    ENTITY = "释读稿"
    OPERATION_TERM = "提交确认"
    ACTION_HOLD = None
    LIST_FIELDS = ["古籍编号", "原文段落", "释读结果", "释读人", "释读日期", "审校人", "备注"]
    REQUIRED_FIELDS = ["古籍编号", "原文段落", "释读结果"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"提交确认": "待确认", "提交释读稿": "已确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回记录"]

    def fuzzy_search(self, keyword: str, limit: int = 20) -> list[dict[str, Any]]:
        """在原文段落和释读结果中进行模糊匹配搜索。"""
        rows = store.rows(self.MODULE)
        results = []
        kw = keyword.strip().lower()
        for row in rows:
            score = 0
            original = str(row.get("原文段落", "")).lower()
            transcript = str(row.get("释读结果", "")).lower()
            # 精确匹配
            if kw in original:
                score += 10
            if kw in transcript:
                score += 10
            # 部分匹配（逐字）
            hits = sum(1 for c in kw if c in original)
            score += hits
            hits = sum(1 for c in kw if c in transcript)
            score += hits
            if score > 0:
                results.append({**row, "_relevance": score})
        results.sort(key=lambda x: x["_relevance"], reverse=True)
        return results[:limit]

    def domain_snapshot(self) -> dict[str, Any]:
        rows = store.rows(self.MODULE)
        by_status = {
            status: sum(1 for row in rows if row.get("status") == status)
            for status in self.STATUS_ORDER
        }
        return {
            "module": self.MODULE, "entity": self.ENTITY,
            "artifact": f"{self.ENTITY}状态记录", "count": len(rows),
            "by_status": by_status, "abnormal": sum(1 for r in rows if r.get("abnormal")),
        }