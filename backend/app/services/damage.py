"""损坏报告领域服务：报告编号、页段解析、确认/撤回状态流转。

接单工作台只接受「已确认」的损坏报告；报告携带的页段（如 BK-0001 的
10-13 页虫蛀）是修复接收单受理范围与页段占用判定的唯一来源。
撤回报告只把状态置为「已撤回」，报告编号与页段永久保留，
其他仍有有效报告覆盖的页段不会因此消失。
"""
from __future__ import annotations

from datetime import date
from typing import Any

from app.services.base import BaseModuleService
from app.services.page_segment import canonical_kind, parse_segments, segment_display
from app.store import store

# 页段在请求体中的可能字段名（兼容不同前端/测试叫法）。
SEGMENT_FIELD_ALIASES = [
    "页段", "页码范围", "页号范围", "页面范围", "页码区间", "页号区间",
    "损坏页段", "受损页段", "页码", "页号", "pages", "page_range",
    "page_segments", "segments",
]
REPORT_NO_ALIASES = ["报告编号", "损坏报告编号", "报告号", "report_no", "report_code", "damage_no", "编号"]
START_PAGE_ALIASES = ["起始页", "开始页", "首页", "start_page", "page_start"]
END_PAGE_ALIASES = ["结束页", "终止页", "末页", "end_page", "page_end"]


def extract_segments(values: dict[str, Any]) -> list[dict[str, Any]]:
    """从登记值中提取并归一化页段列表。"""
    raw_values = [values.get(field) for field in SEGMENT_FIELD_ALIASES if values.get(field) not in (None, "")]
    start = next((values.get(f) for f in START_PAGE_ALIASES if values.get(f) not in (None, "")), None)
    end = next((values.get(f) for f in END_PAGE_ALIASES if values.get(f) not in (None, "")), None)
    return parse_segments(*raw_values, start=start, end=end)


def extract_report_no(values: dict[str, Any]) -> str:
    for field in REPORT_NO_ALIASES:
        value = values.get(field)
        if value not in (None, ""):
            return str(value).strip()
    return ""


class DamageService(BaseModuleService):
    MODULE = "damage"
    ENTITY = "损坏记录"
    OPERATION_TERM = "提交确认"
    ACTION_HOLD = None
    LIST_FIELDS = ["古籍编号", "损坏类型", "发现日期", "发现人", "紧急程度", "处理措施", "修复状态"]
    REQUIRED_FIELDS = ["古籍编号", "损坏类型"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"提交确认": "待确认", "提交损坏记录": "已确认", "撤回记录": "已撤回"}
    ACTION_ALIASES = {
        "确认": "提交损坏记录",
        "确认损坏记录": "提交损坏记录",
        "确认报告": "提交损坏记录",
        "提交确认损坏记录": "提交损坏记录",
        "撤回": "撤回记录",
        "撤回报告": "撤回记录",
        "撤销报告": "撤回记录",
        "withdraw": "撤回记录",
        "confirm": "提交损坏记录",
    }
    NEGATIVE_ACTIONS = ["撤回记录"]

    def _create_entry(self, values: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str]]:
        missing = [
            field for field in self.REQUIRED_FIELDS
            if not str(values.get(field) or "").strip()
        ]
        if missing:
            return None, missing

        book_no = str(values.get("古籍编号", "")).strip()
        if book_no:
            book_rows = [
                r for r in store.rows("book")
                if str(r.get("馆藏编号", "")) == book_no
            ]
            if not book_rows:
                return None, [f"古籍编号 {book_no} 在古籍登记中未找到，请先登记古籍"]

        rows = store.rows(self.MODULE)
        new_id = max((int(row.get("id", 0)) for row in rows), default=0) + 1

        found_date = str(values.get("发现日期", "") or "").strip() or date.today().isoformat()
        segments = extract_segments(values)
        page_text = segment_display(segments)
        report_no = extract_report_no(values) or f"DM-{date.today().year}-{new_id:04d}"

        entry: dict[str, Any] = {"id": new_id}
        # 标准列表字段（发现日期缺省补今天，保证场景可直接登记）。
        for field in self.LIST_FIELDS:
            if field == "发现日期":
                entry[field] = found_date
            else:
                entry[field] = values.get(field, "")
        # 页段与报告编号是接单流程的依据字段，单独持久化。
        entry["报告编号"] = report_no
        entry["页段"] = page_text
        entry["损坏种类"] = canonical_kind(values.get("损坏类型"))
        if segments:
            numeric = [seg for seg in segments if seg.get("kind") == "page"]
            entry["起始页"] = min(seg["start"] for seg in numeric) if numeric else None
            entry["结束页"] = max(seg["end"] for seg in numeric) if numeric else None
        else:
            entry["起始页"] = None
            entry["结束页"] = None
        entry["页段明细"] = segments
        entry["status"] = self.STATUS_ORDER[0]
        entry["pending"] = True
        entry["abnormal"] = False
        rows.append(entry)
        return entry, []

    def _run_action(self, entry_id: int, action: str) -> tuple[dict[str, Any] | None, str]:
        normalized = self.ACTION_ALIASES.get(action.strip(), action.strip())
        if normalized != action:
            action = normalized
        entry, message = super()._run_action(entry_id, action)
        if entry is not None and action == "撤回记录":
            # 撤回只改状态；报告编号、页段明细等依据原样保留。
            entry["撤回时间"] = entry.get("撤回时间") or date.today().isoformat()
        return entry, message

    def confirmed_reports(self, book_no: str | None = None) -> list[dict[str, Any]]:
        """已确认（含已撤回，便于工作台展示来源）的损坏报告。"""
        rows = store.rows(self.MODULE)
        result = []
        for row in rows:
            if book_no and str(row.get("古籍编号", "")) != str(book_no):
                continue
            if row.get("status") in ("已确认", "已撤回"):
                result.append(row)
        return result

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
            "by_status": by_status, "abnormal": sum(1 for row in rows if row.get("abnormal")),
            "urgency_distribution": urgency,
        }
