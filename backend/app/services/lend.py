"""调阅记录领域服务：job-timeline视图，关联古籍、库房管理。"""
from __future__ import annotations
from datetime import datetime
from typing import Any

from app.services.base import BaseModuleService
from app.store import store


class LendService(BaseModuleService):
    MODULE = "lend"
    ENTITY = "调阅单"
    OPERATION_TERM = "提交确认"
    ACTION_HOLD = None
    LIST_FIELDS = ["古籍编号", "调阅人", "调阅目的", "借出日期", "预计归还", "审批人", "状态"]
    REQUIRED_FIELDS = ["古籍编号", "调阅人", "调阅目的"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"提交确认": "待确认", "提交调阅单": "已确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回记录"]

    def _create_entry(self, values: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str]]:
        missing = [
            field for field in self.REQUIRED_FIELDS
            if not str(values.get(field) or "").strip()
        ]
        if missing:
            return None, missing
        # 验证预计归还不早于借出日期
        lend_date = str(values.get("借出日期", "")).strip()
        return_date = str(values.get("预计归还", "")).strip()
        if lend_date and return_date:
            try:
                ld = datetime.strptime(lend_date, "%Y-%m-%d")
                rd = datetime.strptime(return_date, "%Y-%m-%d")
                if rd < ld:
                    return None, [f"预计归还 {return_date} 早于借出日期 {lend_date}"]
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

    def lend_timeline(self) -> list[dict[str, Any]]:
        """返回调阅时间线。"""
        rows = store.rows(self.MODULE)
        timeline = []
        for r in rows:
            timeline.append({
                "id": r["id"],
                "古籍编号": r.get("古籍编号"),
                "调阅人": r.get("调阅人"),
                "借出日期": r.get("借出日期"),
                "预计归还": r.get("预计归还"),
                "状态": r.get("状态"),
                "调阅目的": r.get("调阅目的"),
            })
        timeline.sort(key=lambda x: str(x.get("借出日期", "")) or "9999", reverse=True)
        return timeline

    def domain_snapshot(self) -> dict[str, Any]:
        rows = store.rows(self.MODULE)
        by_status = {
            status: sum(1 for row in rows if row.get("status") == status)
            for status in self.STATUS_ORDER
        }
        # 关联库房管理：统计调阅涉及的书籍
        book_ids = set(str(r.get("古籍编号", "")) for r in rows)
        storage_rows = store.rows("storage")
        return {
            "module": self.MODULE, "entity": self.ENTITY,
            "artifact": f"{self.ENTITY}状态记录", "count": len(rows),
            "by_status": by_status, "abnormal": sum(1 for r in rows if r.get("abnormal")),
            "unique_books_lent": len(book_ids),
            "storage_locations": len(storage_rows),
            "timeline": self.lend_timeline()[:10],
        }