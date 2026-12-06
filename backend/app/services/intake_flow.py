"""修复接收工作台领域服务。

覆盖整条接单链路：

1. 报告人选中一笔「已确认」损坏报告 → 开具带受理范围（古籍+损坏种类+页段）的
   修复接收单；同一原报告+原申请（幂等键/申请编号）网络重试只找回同一张单。
2. 接收视图按古籍、损坏种类聚合页段与报告来源；派工把受理范围切成页段工单
   （修复工序接单列表）。
3. 派工时按 ``(古籍, 损坏种类, 页键)`` 做占用判定：已被待领取/已领取/已开工
   工单占有的页段不再生成第二张可开工同类工单；不同损坏种类（如封面脱落）互不影响。
4. 修复师在接单列表领取页段并录入实际开工；开工记录只追加、永不覆盖。
5. 损坏报告撤回后，页段依据按「当前仍有效（已确认且未撤回）的报告」重新计算：
   仍有第二份报告覆盖的页段可继续登记结果；失去全部依据且未完成实物复核的页段
   必须等待实物复核，系统给出明确的可登记/被阻断判定。
"""
from __future__ import annotations

from datetime import datetime
from typing import Any

from app.services.page_segment import (
    all_keys,
    canonical_kind,
    contiguous_segments,
    parse_segments,
    segment_display,
)
from app.store import store

COLLECTION_KEY = "intake_workflow"
DEFAULT_WF: dict[str, Any] = {
    "orders": [],
    "tasks": [],
    "events": [],
    "seq": {"order": 0, "task": 0, "event": 0},
}

# 工单状态机
TASK_PENDING = "待领取"
TASK_CLAIMED = "已领取"
TASK_STARTED = "已开工"
TASK_DONE = "已完成"
TASK_CANCELLED = "已取消"
ACTIVE_TASK_STATUSES = {TASK_PENDING, TASK_CLAIMED, TASK_STARTED}

ORDER_PENDING_DISPATCH = "待派工"
ORDER_DISPATCHED = "已派工"

REINSP_NONE = "未复核"
REINSP_WAITING = "待实物复核"
REINSP_PASSED = "复核通过"
REINSP_REJECTED = "复核不通过"

OPERATOR_FIELDS = ["修复师", "领取人", "修复人", "操作员", "操作人", "师傅", "operator", "repairer", "master", "actor"]
RESULT_FIELDS = ["修复结果", "实际修复结果", "修复记录", "处理结果", "结果说明", "result", "repair_result", "note"]
CONCLUSION_FIELDS = ["复核结论", "实物复核结论", "结论", "复核结果", "conclusion", "review_result"]
INSPECTOR_FIELDS = ["复核人", "实物复核人", "检验人", "鉴定人", "inspector", "reviewer"]
PAGE_FIELDS = ["pages", "pageNumbers", "page_numbers", "页", "页号", "页码", "目标页", "page_list", "target_pages"]
KEY_FIELDS = [
    "idempotency_key", "idempotencyKey", "幂等键", "幂等号", "幂等标识", "request_id", "requestId",
    "client_request_id", "clientRequestId", "client_token", "clientToken",
    "idempotent_key", "idempotentKey", "dedup_key", "dedupKey", "token",
]
APPLY_NO_FIELDS = ["apply_no", "applyNo", "申请编号", "申请号", "application_no", "applicationNo",
                   "request_no", "requestNo", "application_id", "applicationId"]
DAMAGE_REF_FIELDS = [
    "damage_id", "damageId", "damage_report_id", "damageReportId", "damage_record_id", "damageRecordId",
    "report_id", "reportId", "damage_ref", "damageRef",
    "损坏记录id", "损坏报告id", "损坏记录编号", "报告id",
]
REPORT_NO_FIELDS = ["报告编号", "损坏报告编号", "报告号", "report_no", "reportNo",
                    "damage_no", "damageNo", "report_code", "reportCode"]
BOOK_FIELDS = ["古籍编号", "馆藏编号", "book_no", "bookNo", "book_id", "bookId", "book"]
KIND_FIELDS = ["损坏类型", "损坏种类", "damage_type", "damageType", "kind"]


def now_text() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def year_text() -> str:
    return datetime.now().strftime("%Y")


def unwrap_body(body: Any) -> dict[str, Any]:
    """兼容 ``{...}`` 与通用登记风格 ``{"values": {...}}`` / ``{"data": {...}}``。"""
    if not isinstance(body, dict):
        return {}
    for wrapper in ("values", "data", "payload", "form"):
        inner = body.get(wrapper)
        if isinstance(inner, dict) and inner:
            merged = dict(body)
            merged.update(inner)
            return merged
    return dict(body)


def first_value(data: dict[str, Any], fields: list[str], default: Any = "") -> Any:
    for field in fields:
        if field in data and data[field] not in (None, ""):
            return data[field]
    return default


def coerce_page_key(value: Any) -> Any:
    """页键归一：纯数字字符串转 int，其余保留字符串（如「封面」）。"""
    if isinstance(value, bool):
        return str(value)
    if isinstance(value, int):
        return value
    text = str(value).strip()
    if text.isdigit():
        return int(text)
    return text


class IntakeFlowService:
    """接单工作台与页段工单的全部领域规则。"""

    # ------------------------------------------------------------------ 读取
    def workflow(self) -> dict[str, Any]:
        return store.collection_get(COLLECTION_KEY, DEFAULT_WF)

    @staticmethod
    def _add_event(wf: dict[str, Any], event_type: str, actor: str = "",
                   detail: str = "", **refs: Any) -> dict[str, Any]:
        """追加一条只增不改的审计事件（同时用于工单/接收单历史）。"""
        wf.setdefault("seq", {"order": 0, "task": 0, "event": 0})
        wf["seq"]["event"] += 1
        event: dict[str, Any] = {
            "id": wf["seq"]["event"],
            "type": event_type,
            "at": refs.pop("at", None) or now_text(),
            "actor": actor,
            "detail": detail,
        }
        event.update(refs)
        wf.setdefault("events", []).append(event)
        return event

    def list_orders(self, *, book: str | None = None, status: str | None = None,
                    page: int = 1, size: int = 20) -> tuple[list[dict[str, Any]], int]:
        wf = self.workflow()
        rows = list(wf["orders"])
        if book:
            rows = [o for o in rows if str(o.get("古籍编号", "")) == str(book)]
        if status:
            rows = [o for o in rows if o.get("status") == status]
        rows.sort(key=lambda o: o.get("id", 0), reverse=True)
        total = len(rows)
        start = (page - 1) * size
        return rows[start:start + size], total

    def list_tasks(self, *, book: str | None = None, status: str | None = None,
                   order_id: Any = None, master: str | None = None,
                   kind: str | None = None, page: int = 1, size: int = 20) -> tuple[list[dict[str, Any]], int]:
        wf = self.workflow()
        rows = list(wf["tasks"])
        if book:
            rows = [t for t in rows if str(t.get("古籍编号", "")) == str(book)]
        if status:
            rows = [t for t in rows if t.get("status") == status]
        if order_id not in (None, ""):
            order = self.find_order(wf, order_id)
            oid = order["id"] if order else self._as_int(order_id)
            rows = [t for t in rows if t.get("order_id") == oid or str(t.get("接收单号")) == str(order_id)]
        if master:
            rows = [t for t in rows if master in str(t.get("修复师", ""))]
        if kind:
            target = canonical_kind(kind)
            rows = [t for t in rows if t.get("损坏种类") == target or str(t.get("损坏类型")) == str(kind)]
        rows.sort(key=lambda t: t.get("id", 0), reverse=True)
        total = len(rows)
        start = (page - 1) * size
        return rows[start:start + size], total

    def claim_list(self, *, book: str | None = None) -> list[dict[str, Any]]:
        """修复工序接单列表：所有待领取页段工单（带报告来源与受理单信息）。"""
        tasks, _ = self.list_tasks(book=book, status=TASK_PENDING, size=1_000_000)
        return [self.task_summary(t) for t in tasks]

    def get_order(self, ref: Any) -> dict[str, Any] | None:
        wf = self.workflow()
        return self.find_order(wf, ref)

    def get_task(self, ref: Any) -> dict[str, Any] | None:
        wf = self.workflow()
        return self.find_task(wf, ref)

    def events(self, *, task_id: Any = None, limit: int = 200) -> list[dict[str, Any]]:
        wf = self.workflow()
        rows = list(wf["events"])
        if task_id not in (None, ""):
            task = self.find_task(wf, task_id)
            tid = task["id"] if task else self._as_int(task_id)
            rows = [e for e in rows if e.get("task_id") == tid]
        rows.sort(key=lambda e: e.get("id", 0), reverse=True)
        return rows[:limit]

    # ------------------------------------------------------------ 引用查找
    @staticmethod
    def _as_int(value: Any) -> int | None:
        try:
            return int(str(value).strip())
        except (TypeError, ValueError):
            return None

    def find_damage(self, ref: Any, report_no: Any = None) -> dict[str, Any] | None:
        rows = store.rows("damage")
        if ref not in (None, ""):
            rid = self._as_int(ref)
            if rid is not None:
                for row in rows:
                    if int(row.get("id", -1)) == rid:
                        return row
            text = str(ref).strip()
            for row in rows:
                if str(row.get("报告编号", "")) == text or str(row.get("id")) == text:
                    return row
        if report_no not in (None, ""):
            text = str(report_no).strip()
            for row in rows:
                if str(row.get("报告编号", "")) == text:
                    return row
        return None

    @staticmethod
    def find_order(wf: dict[str, Any], ref: Any) -> dict[str, Any] | None:
        if ref is None:
            return None
        oid = IntakeFlowService._as_int(ref)
        text = str(ref).strip()
        for order in wf["orders"]:
            if oid is not None and order.get("id") == oid:
                return order
            if str(order.get("接收单号", "")) == text or str(order.get("申请编号", "")) == text:
                return order
        return None

    @staticmethod
    def find_task(wf: dict[str, Any], ref: Any) -> dict[str, Any] | None:
        if ref is None:
            return None
        tid = IntakeFlowService._as_int(ref)
        text = str(ref).strip()
        for task in wf["tasks"]:
            if tid is not None and task.get("id") == tid:
                return task
            if str(task.get("工单编号", "")) == text:
                return task
        return None

    # ------------------------------------------------------------ 依据/占用
    @staticmethod
    def report_segments(report: dict[str, Any]) -> list[dict[str, Any]]:
        segments = report.get("页段明细")
        if isinstance(segments, list) and segments:
            return segments
        return parse_segments(report.get("页段") or report.get("页码范围") or "")

    def active_reports_for(self, book: str, kind: str, key: Any) -> list[dict[str, Any]]:
        """当前仍可作为修复依据的损坏报告：已确认且未撤回、覆盖该页键、同类。"""
        result = []
        for report in store.rows("damage"):
            if str(report.get("古籍编号", "")) != str(book):
                continue
            if canonical_kind(report.get("损坏类型")) != kind:
                continue
            if report.get("status") != "已确认":
                continue
            if key in all_keys(self.report_segments(report)):
                result.append(report)
        return result

    def occupancy_index(self, wf: dict[str, Any], book: str, kind: str) -> dict[Any, list[dict[str, Any]]]:
        """页键 -> 仍在流转（待领取/已领取/已开工）的同类工单。"""
        index: dict[Any, list[dict[str, Any]]] = {}
        for task in wf["tasks"]:
            if str(task.get("古籍编号", "")) != str(book):
                continue
            if task.get("损坏种类") != kind:
                continue
            if task.get("status") not in ACTIVE_TASK_STATUSES:
                continue
            for key in task.get("page_keys", []):
                index.setdefault(key, []).append(task)
        return index

    def page_basis(self, task: dict[str, Any], key: Any) -> dict[str, Any]:
        reports = self.active_reports_for(task["古籍编号"], task["损坏种类"], key)
        reinspection = task.get("reinspection") or {}
        granted = set(reinspection.get("granted_pages") or [])
        reinsp_passed = reinspection.get("status") == REINSP_PASSED and key in granted
        return {
            "page": key,
            "label": self._page_label(task, key),
            "reports": [self.report_source(r) for r in reports],
            "report_basis": bool(reports),
            "reinspection_passed": bool(reinsp_passed),
            "reinspection_status": reinspection.get("status", REINSP_NONE),
            "allowed": bool(reports) or reinsp_passed,
        }

    @staticmethod
    def _page_label(task: dict[str, Any], key: Any) -> str:
        for seg in task.get("segments", [task.get("segment", {})]):
            if not isinstance(seg, dict):
                continue
            if key in seg.get("keys", []):
                return str(seg.get("label", key))
        return f"{key}页" if isinstance(key, int) else str(key)

    def task_readiness(self, task: dict[str, Any]) -> dict[str, Any]:
        """判定该工单各页当前能否登记实际修复结果，以及是否必须等实物复核。"""
        pages = [self.page_basis(task, key) for key in task.get("page_keys", [])]
        allowed = [p for p in pages if p["allowed"]]
        blocked = [p for p in pages if not p["allowed"]]
        reinspection = task.get("reinspection") or {}
        if blocked:
            blocked_labels = "、".join(str(p["page"]) for p in blocked)
            active_sources = sorted({
                src["报告编号"]
                for p in allowed for src in p["reports"]
            })
            if reinspection.get("status") == REINSP_WAITING:
                message = (
                    f"第 {blocked_labels} 页的损坏报告依据已撤回且暂无其他有效报告覆盖，"
                    f"已申请实物复核；复核通过前不能登记这些页的实际修复结果。"
                )
            elif reinspection.get("status") == REINSP_PASSED:
                # 复核通过但未覆盖这些页（理论上不会），仍按阻断处理
                message = f"第 {blocked_labels} 页尚未取得有效的实物复核依据，暂不能登记修复结果。"
            else:
                message = (
                    f"第 {blocked_labels} 页原损坏报告已撤回且无其他有效报告覆盖，"
                    f"按规程须先完成实物复核，复核确认后才能继续登记实际修复结果；"
                    + (f"其余页仍有报告 {'、'.join(active_sources)} 依据，可继续登记。" if active_sources else "请先安排实物复核。")
                )
        else:
            message = "全部页段均有有效损坏报告依据（或已通过实物复核），可以登记实际修复结果。"
        return {
            "can_register_result": not blocked,
            "allowed_pages": [p["page"] for p in allowed],
            "blocked_pages": [p["page"] for p in blocked],
            "page_basis": pages,
            "reinspection_status": reinspection.get("status", REINSP_NONE),
            "requires_reinspection": bool(blocked) and reinspection.get("status") != REINSP_PASSED,
            "message": message,
        }

    @staticmethod
    def report_source(report: dict[str, Any]) -> dict[str, Any]:
        segments = IntakeFlowService.report_segments(report)
        return {
            "damage_id": report.get("id"),
            "报告编号": report.get("报告编号") or f"DM-{report.get('id'):04d}",
            "古籍编号": report.get("古籍编号"),
            "损坏类型": report.get("损坏类型"),
            "损坏种类": canonical_kind(report.get("损坏类型")),
            "页段": segment_display(segments) or report.get("页段", ""),
            "status": report.get("status"),
            "active": report.get("status") == "已确认",
        }

    def task_summary(self, task: dict[str, Any]) -> dict[str, Any]:
        readiness = self.task_readiness(task)
        return {
            "id": task["id"],
            "工单编号": task.get("工单编号"),
            "order_id": task.get("order_id"),
            "接收单号": task.get("接收单号"),
            "damage_id": task.get("damage_id"),
            "报告编号": task.get("报告编号"),
            "古籍编号": task.get("古籍编号"),
            "损坏类型": task.get("损坏类型"),
            "损坏种类": task.get("损坏种类"),
            "页段": task.get("segment", {}).get("label") if task.get("segment") else task.get("页段"),
            "pages": task.get("pages", []),
            "page_keys": task.get("page_keys", []),
            "status": task.get("status"),
            "修复师": task.get("修复师", ""),
            "claimed_at": task.get("claimed_at"),
            "started_at": task.get("started_at"),
            "start_record": task.get("start_record"),
            "result": task.get("result", ""),
            "reinspection_status": (task.get("reinspection") or {}).get("status", REINSP_NONE),
            "can_register_result": readiness["can_register_result"],
            "blocked_pages": readiness["blocked_pages"],
            "allowed_pages": readiness["allowed_pages"],
            "readiness_message": readiness["message"],
            "created_at": task.get("created_at"),
        }

    def order_detail(self, order: dict[str, Any], wf: dict[str, Any] | None = None) -> dict[str, Any]:
        wf = wf or self.workflow()
        tasks = [t for t in wf["tasks"] if t.get("order_id") == order["id"]]
        scope_keys = set(order.get("scope_keys", []))
        source_reports = self._reports_covering(order["古籍编号"], order["损坏种类"], scope_keys)
        occupancy = self.occupancy_index(wf, order["古籍编号"], order["损坏种类"])
        remaining = sorted(
            (k for k in scope_keys if not occupancy.get(k)),
            key=lambda k: (not isinstance(k, int), k if isinstance(k, int) else str(k)),
        )
        detail = dict(order)
        detail["tasks"] = [self.task_summary(t) for t in tasks]
        detail["source_reports"] = source_reports
        detail["remaining_pages"] = remaining
        detail["dispatch_plan"] = {
            "free_segments": [s for s in contiguous_segments(set(remaining))],
            "occupied_links": order.get("overlap_links", []),
        }
        return detail

    def _reports_covering(self, book: str, kind: str, keys: set[Any]) -> list[dict[str, Any]]:
        sources: dict[Any, dict[str, Any]] = {}
        for report in store.rows("damage"):
            if str(report.get("古籍编号", "")) != str(book):
                continue
            if canonical_kind(report.get("损坏类型")) != kind:
                continue
            rkeys = all_keys(self.report_segments(report))
            if keys & rkeys:
                src = self.report_source(report)
                sources[report.get("id")] = src
        return sorted(sources.values(), key=lambda s: str(s["报告编号"]))

    # ------------------------------------------------------------ 发起接收
    def create_order(self, body: dict[str, Any]) -> tuple[dict[str, Any] | None, str, bool]:
        data = unwrap_body(body)
        ref = first_value(data, DAMAGE_REF_FIELDS)
        report_no = first_value(data, REPORT_NO_FIELDS)
        report = self.find_damage(ref, report_no)
        if report is None:
            return None, "未找到选中的损坏记录：发起修复接收必须选择一笔已确认损坏报告", False
        if report.get("status") != "已确认":
            return None, (
                f"损坏报告 {report.get('报告编号')} 当前状态为「{report.get('status')}」，"
                "只有「已确认」损坏记录才能发起修复接收"
            ), False

        key = str(first_value(data, KEY_FIELDS, "") or "").strip()
        apply_no = str(first_value(data, APPLY_NO_FIELDS, "") or "").strip()
        order_ref = first_value(data, ["接收单号", "order_no", "order_id"])

        with store.edit_collection(COLLECTION_KEY, DEFAULT_WF) as wf:
            existing = self._find_idempotent_order(wf, key, apply_no, order_ref)
            if existing is not None:
                return existing, (
                    f"网络重试已找回同一张修复接收单 {existing['接收单号']}"
                    f"（申请编号 {existing['申请编号']}），受理范围 {existing.get('受理范围')}，未重复派工"
                ), True

            wf["seq"]["order"] += 1
            oid = wf["seq"]["order"]
            year = year_text()
            order_no = f"JS-{year}-{oid:04d}"
            if not apply_no:
                apply_no = f"SQ-{year}-{oid:04d}"
            segments = self.report_segments(report)
            scope_keys = sorted(
                all_keys(segments),
                key=lambda k: (not isinstance(k, int), k if isinstance(k, int) else str(k)),
            )
            actor = str(first_value(data, OPERATOR_FIELDS, "") or report.get("发现人", "") or "")
            order = {
                "id": oid,
                "接收单号": order_no,
                "申请编号": apply_no,
                "idempotency_key": key,
                "damage_id": report.get("id"),
                "报告编号": report.get("报告编号") or f"DM-{report.get('id'):04d}",
                "古籍编号": report.get("古籍编号"),
                "损坏类型": report.get("损坏类型", ""),
                "损坏种类": canonical_kind(report.get("损坏类型")),
                "受理范围": segment_display(segments) or "整册",
                "scope_segments": segments,
                "scope_keys": scope_keys,
                "applicant": actor,
                "remark": str(first_value(data, ["remark", "备注", "note"], "") or ""),
                "status": ORDER_PENDING_DISPATCH,
                "created_at": now_text(),
                "dispatched_at": None,
                "task_ids": [],
                "overlap_links": [],
                "history": [],
            }
            event = self._add_event(
                wf, "order_created", actor=actor,
                detail=f"按损坏报告 {order['报告编号']} 开具修复接收单 {order_no}，受理范围：{order['受理范围']}",
                order_id=oid,
            )
            order["history"].append(event)
            wf["orders"].append(order)

            if bool(data.get("auto_dispatch") or data.get("立即派工")):
                self._dispatch(wf, order, data)

            return order, (
                f"已按损坏报告 {order['报告编号']} 取得修复接收单 {order_no}，"
                f"受理范围：{order['古籍编号']} {order['损坏种类']} {order['受理范围']}"
            ), False

    @staticmethod
    def _find_idempotent_order(wf: dict[str, Any], key: str, apply_no: str, order_ref: Any) -> dict[str, Any] | None:
        if key:
            for order in wf["orders"]:
                if order.get("idempotency_key") == key:
                    return order
        if apply_no:
            for order in wf["orders"]:
                if str(order.get("申请编号", "")) == apply_no:
                    return order
        if order_ref not in (None, ""):
            text = str(order_ref).strip()
            for order in wf["orders"]:
                if str(order.get("接收单号", "")) == text or str(order.get("id")) == text:
                    return order
        return None

    # ------------------------------------------------------------ 派工
    def dispatch_order(self, order_ref: Any, body: dict[str, Any] | None = None) -> tuple[dict[str, Any] | None, str, list[dict[str, Any]]]:
        body = unwrap_body(body or {})
        with store.edit_collection(COLLECTION_KEY, DEFAULT_WF) as wf:
            order = self.find_order(wf, order_ref)
            if order is None:
                return None, f"修复接收单 {order_ref} 不存在", []
            if order.get("task_ids"):
                tasks = [t for t in wf["tasks"] if t.get("order_id") == order["id"]]
                return order, f"接收单 {order['接收单号']} 已派工，返回既有页段工单，不重复派工", tasks
            ok, message, tasks = self._dispatch(wf, order, body)
            return order, message, tasks

    def _dispatch(self, wf: dict[str, Any], order: dict[str, Any], body: dict[str, Any]) -> tuple[bool, str, list[dict[str, Any]]]:
        book = order["古籍编号"]
        kind = order["损坏种类"]
        occupancy = self.occupancy_index(wf, book, kind)
        created: list[dict[str, Any]] = []
        links: list[dict[str, Any]] = []
        seen_links: set[tuple[Any, int]] = set()

        for seg in order.get("scope_segments") or []:
            seg_keys = set(seg.get("keys", []))
            occupied_keys = {k: occupancy.get(k, []) for k in seg_keys if occupancy.get(k)}
            for key, tasks in occupied_keys.items():
                for task in tasks:
                    marker = (key, task["id"])
                    if marker in seen_links:
                        continue
                    seen_links.add(marker)
                    links.append({
                        "page": key,
                        "page_label": self._page_label(task, key),
                        "task_id": task["id"],
                        "工单编号": task.get("工单编号"),
                        "status": task.get("status"),
                        "修复师": task.get("修复师", ""),
                        "接收单号": task.get("接收单号"),
                        "报告编号": task.get("报告编号"),
                    })
            free_keys = seg_keys - set(occupied_keys.keys())
            for free_seg in contiguous_segments(free_keys):
                task = self._build_task(wf, order, free_seg, body)
                wf["tasks"].append(task)
                order.setdefault("task_ids", []).append(task["id"])
                created.append(task)

        order["status"] = ORDER_DISPATCHED
        order["dispatched_at"] = now_text()
        # 保留全部重叠关联（同一页可能关联多张历史工单时去重）。
        existing_links = {(l.get("page"), l.get("task_id")) for l in order.get("overlap_links", [])}
        for link in links:
            if (link["page"], link["task_id"]) not in existing_links:
                order.setdefault("overlap_links", []).append(link)

        actor = str(first_value(body, OPERATOR_FIELDS, "") or order.get("applicant", "") or "受理台")
        event = self._add_event(
            wf, "order_dispatched", actor=actor, order_id=order["id"],
            detail=(
                f"接收单 {order['接收单号']} 派工：新建 {len(created)} 张待领取页段工单"
                f"（{ '、'.join(t['工单编号'] for t in created) or '无新增' }）；"
                f"已领走/在修页段 {len(links)} 处沿用既有工单，不重复发出同类工单"
            ),
        )
        order.setdefault("history", []).append(event)
        for task in created:
            task_event = self._add_event(
                wf, "task_created", actor=actor, task_id=task["id"], order_id=order["id"],
                detail=f"按接收单 {order['接收单号']} 派工生成 {task['工单编号']}，范围 {task['segment']['label']}，进入修复工序接单列表",
            )
            task.setdefault("events", []).append(task_event)

        if created:
            message = (
                f"接收单 {order['接收单号']} 已派工，生成 {len(created)} 张可领取工单："
                + "、".join(f"{t['工单编号']}（{t['segment']['label']}）" for t in created)
            )
        else:
            message = (
                f"接收单 {order['接收单号']} 的受理页段均已被同类在修工单覆盖，"
                "未发出第二份可开工工单；请在工作台展开查看报告来源与关联工单"
            )
        if links:
            message += f"；{len(links)} 处已领走页段关联既有工单"
        return True, message, created

    def _build_task(self, wf: dict[str, Any], order: dict[str, Any], seg: dict[str, Any], body: dict[str, Any]) -> dict[str, Any]:
        wf["seq"]["task"] += 1
        tid = wf["seq"]["task"]
        return {
            "id": tid,
            "工单编号": f"GD-{year_text()}-{tid:04d}",
            "order_id": order["id"],
            "接收单号": order["接收单号"],
            "damage_id": order.get("damage_id"),
            "报告编号": order.get("报告编号"),
            "古籍编号": order["古籍编号"],
            "损坏类型": order.get("损坏类型", ""),
            "损坏种类": order["损坏种类"],
            "segment": seg,
            "pages": list(seg.get("pages", [])),
            "page_keys": list(seg.get("keys", [])),
            "status": TASK_PENDING,
            "修复师": "",
            "claimed_at": None,
            "started_at": None,
            "start_record": None,
            "result": "",
            "result_records": [],
            "reinspection": {"status": REINSP_NONE, "granted_pages": [], "records": []},
            "events": [],
            "created_at": now_text(),
        }

    # ------------------------------------------------------------ 领取/开工
    def claim_task(self, task_ref: Any, body: dict[str, Any]) -> tuple[dict[str, Any] | None, str, bool]:
        data = unwrap_body(body)
        with store.edit_collection(COLLECTION_KEY, DEFAULT_WF) as wf:
            task = self.find_task(wf, task_ref)
            if task is None:
                return None, f"修复工序工单 {task_ref} 不存在", False
            ok, message = self._claim(wf, task, data)
            return task, message, ok

    def _claim(self, wf: dict[str, Any], task: dict[str, Any], data: dict[str, Any]) -> tuple[bool, str]:
        actor = str(first_value(data, OPERATOR_FIELDS, "") or data.get("remark") or "").strip()
        if task.get("status") == TASK_CLAIMED or task.get("status") == TASK_STARTED or task.get("status") == TASK_DONE:
            return False, f"工单 {task['工单编号']} 已由 {task.get('修复师') or '其他修复师'} 领取/处理，不能重复领取"
        if task.get("status") == TASK_CANCELLED:
            return False, f"工单 {task['工单编号']} 已取消，不能领取"
        if not actor:
            return False, "领取工单必须登记修复师（例如：甲师傅）"
        task["status"] = TASK_CLAIMED
        task["修复师"] = actor
        task["claimed_at"] = now_text()
        event = self._add_event(
            wf, "task_claimed", actor=actor, task_id=task["id"], order_id=task.get("order_id"),
            detail=f"修复师 {actor} 领取工单 {task['工单编号']}（{task['古籍编号']} {task['损坏种类']} {task['segment']['label']}）",
        )
        task.setdefault("events", []).append(event)
        return True, f"{actor} 已领取 {task['工单编号']}（{task['segment']['label']}），可录入实际开工"

    def start_task(self, task_ref: Any, body: dict[str, Any]) -> tuple[dict[str, Any] | None, str, bool]:
        data = unwrap_body(body)
        with store.edit_collection(COLLECTION_KEY, DEFAULT_WF) as wf:
            task = self.find_task(wf, task_ref)
            if task is None:
                return None, f"修复工序工单 {task_ref} 不存在", False
            ok, message = self._start(wf, task, data)
            return task, message, ok

    def _start(self, wf: dict[str, Any], task: dict[str, Any], data: dict[str, Any]) -> tuple[bool, str]:
        actor = str(first_value(data, OPERATOR_FIELDS, "") or task.get("修复师") or data.get("remark") or "").strip()
        if task.get("start_record"):
            rec = task["start_record"]
            return False, (
                f"工单 {task['工单编号']} 已有开工记录：{rec.get('operator')} 于 {rec.get('at')} 实际开工，"
                "原开工记录始终可查，不能重复录入或覆盖"
            )
        if task.get("status") == TASK_PENDING:
            if not actor:
                return False, "录入实际开工需要登记修复师；可先领取工单"
            claim_ok, claim_msg = self._claim(wf, task, data)
            if not claim_ok:
                return False, claim_msg
        if task.get("status") not in (TASK_CLAIMED,):
            return False, f"工单当前状态为「{task.get('status')}」，不能录入开工"
        start_at = str(first_value(data, ["开工时间", "实际开工时间", "开始时间", "start_time", "started_at"], "") or now_text())
        note = str(first_value(data, ["开工备注", "备注", "note", "remark"], "") or "")
        task["status"] = TASK_STARTED
        task["started_at"] = start_at
        # 开工记录是审计凭据，只写一次并随工单永久保留。
        task["start_record"] = {
            "operator": actor or task.get("修复师"),
            "at": start_at,
            "note": note,
            "recorded_at": now_text(),
        }
        event = self._add_event(
            wf, "task_started", actor=actor or task.get("修复师", ""),
            task_id=task["id"], order_id=task.get("order_id"),
            detail=f"录入实际开工：{actor or task.get('修复师')} 于 {start_at} 开始处理 {task['segment']['label']}"
                   + (f"；备注：{note}" if note else ""),
        )
        task.setdefault("events", []).append(event)
        return True, f"已为 {task['工单编号']} 录入实际开工：{actor or task.get('修复师')} 于 {start_at}"

    # ------------------------------------------------------------ 结果登记
    def register_result(self, task_ref: Any, body: dict[str, Any]) -> tuple[dict[str, Any] | None, str, dict[str, Any]]:
        data = unwrap_body(body)
        with store.edit_collection(COLLECTION_KEY, DEFAULT_WF) as wf:
            task = self.find_task(wf, task_ref)
            if task is None:
                return None, f"修复工序工单 {task_ref} 不存在", {"ok": False}
            ok, message, extra = self._register_result(wf, task, data)
            extra["ok"] = ok
            return task, message, extra

    def _target_keys(self, task: dict[str, Any], data: dict[str, Any]) -> list[Any]:
        raw_pages = first_value(data, PAGE_FIELDS, None)
        if raw_pages in (None, ""):
            return list(task.get("page_keys", []))
        if isinstance(raw_pages, str):
            # 支持 "10,11" / "10-11" / "10至11"
            from app.services.page_segment import parse_segments

            keys: list[Any] = []
            for seg in parse_segments(raw_pages):
                keys.extend(seg.get("keys", []))
        elif isinstance(raw_pages, (list, tuple)):
            keys = [coerce_page_key(p) for p in raw_pages]
        else:
            keys = [coerce_page_key(raw_pages)]
        valid = set(task.get("page_keys", []))
        return [k for k in keys if k in valid] or list(task.get("page_keys", []))

    def _register_result(self, wf: dict[str, Any], task: dict[str, Any], data: dict[str, Any]) -> tuple[bool, str, dict[str, Any]]:
        if task.get("status") not in (TASK_STARTED, TASK_DONE):
            return False, f"工单 {task['工单编号']} 尚未录入实际开工，不能登记修复结果", {"ok": False, "readiness": self.task_readiness(task)}
        result_text = str(first_value(data, RESULT_FIELDS, "") or "").strip()
        if not result_text:
            return False, "请填写实际修复结果（如：虫蛀补洞完成、逐叶补纸）", {"ok": False, "readiness": self.task_readiness(task)}
        actor = str(first_value(data, OPERATOR_FIELDS, "") or task.get("修复师", "") or "").strip()
        target_keys = self._target_keys(task, data)
        basis = [self.page_basis(task, key) for key in target_keys]
        blocked = [p for p in basis if not p["allowed"]]
        readiness = self.task_readiness(task)
        if blocked:
            blocked_pages = [p["page"] for p in blocked]
            allowed_names = "、".join(str(p["page"]) for p in basis if p["allowed"]) or "无"
            message = (
                f"工单 {task['工单编号']} 第 {'、'.join(str(p['page']) for p in blocked)} 页缺少有效报告依据"
                "（原报告已撤回且无其他报告覆盖，或实物复核尚未通过），按规程必须先完成实物复核，"
                f"暂不能登记这些页的实际修复结果；本次可登记页：{allowed_names}。"
                "原开工记录仍可在工单详情与事件流中查考。"
            )
            return False, message, {
                "ok": False,
                "blocked_pages": blocked_pages,
                "allowed_pages": [p["page"] for p in basis if p["allowed"]],
                "requires_reinspection": True,
                "readiness": readiness,
            }

        record = {
            "id": wf["seq"]["event"] + 1,
            "at": now_text(),
            "operator": actor,
            "pages": target_keys,
            "result": result_text,
            "note": str(first_value(data, ["备注", "note", "remark"], "") or ""),
        }
        task.setdefault("result_records", []).append(record)
        task["result"] = result_text
        event = self._add_event(
            wf, "result_registered", actor=actor, task_id=task["id"], order_id=task.get("order_id"),
            detail=f"登记实际修复结果（页 {'、'.join(str(k) for k in target_keys)}）：{result_text}",
        )
        task.setdefault("events", []).append(event)

        completed = bool(data.get("complete") or data.get("完工") or data.get("完成") or str(data.get("action", "")) in ("完成", "完工"))
        if completed and task.get("status") == TASK_STARTED:
            task["status"] = TASK_DONE
            done_event = self._add_event(
                wf, "task_completed", actor=actor, task_id=task["id"], order_id=task.get("order_id"),
                detail=f"工单 {task['工单编号']} 修复完成并登记结果",
            )
            task.setdefault("events", []).append(done_event)
        return True, (
            f"已登记工单 {task['工单编号']} 第 {'、'.join(str(k) for k in target_keys)} 页的实际修复结果"
            + ("，工单标记完成" if completed else "")
        ), {"ok": True, "readiness": self.task_readiness(task), "record": record}

    # ------------------------------------------------------------ 实物复核
    def request_reinspection(self, task_ref: Any, body: dict[str, Any]) -> tuple[dict[str, Any] | None, str]:
        data = unwrap_body(body)
        with store.edit_collection(COLLECTION_KEY, DEFAULT_WF) as wf:
            task = self.find_task(wf, task_ref)
            if task is None:
                return None, f"修复工序工单 {task_ref} 不存在"
            task.setdefault("reinspection", {"status": REINSP_NONE, "granted_pages": [], "records": []})
            task["reinspection"]["status"] = REINSP_WAITING
            actor = str(first_value(data, INSPECTOR_FIELDS, "") or first_value(data, OPERATOR_FIELDS, "") or task.get("修复师", ""))
            event = self._add_event(
                wf, "reinspection_requested", actor=actor, task_id=task["id"], order_id=task.get("order_id"),
                detail=f"第 {'、'.join(str(k) for k in self.task_readiness(task)['blocked_pages']) or '相关'} 页失去报告依据，申请实物复核",
            )
            task.setdefault("events", []).append(event)
            return task, f"工单 {task['工单编号']} 已进入「待实物复核」，复核通过前阻断失据页的结果登记"

    def submit_reinspection(self, task_ref: Any, body: dict[str, Any]) -> tuple[dict[str, Any] | None, str]:
        data = unwrap_body(body)
        with store.edit_collection(COLLECTION_KEY, DEFAULT_WF) as wf:
            task = self.find_task(wf, task_ref)
            if task is None:
                return None, f"修复工序工单 {task_ref} 不存在"
            rec, passed = self._reinspect(wf, task, data)
            return task, (
                f"实物复核已记录（{rec['inspector']}）：{rec['conclusion']}；"
                + (f"第 {'、'.join(str(p) for p in rec['pages'])} 页恢复修复依据，甲师傅可继续登记实际修复结果"
                   if passed else "复核结论未确认损坏仍存在，相关页仍不能登记修复结果")
            )

    def _reinspect(self, wf: dict[str, Any], task: dict[str, Any], data: dict[str, Any]) -> tuple[dict[str, Any], bool]:
        readiness = self.task_readiness(task)
        target = self._target_keys(task, data) if first_value(data, PAGE_FIELDS, None) not in (None, "") else readiness["blocked_pages"] or list(task.get("page_keys", []))
        conclusion = str(first_value(data, CONCLUSION_FIELDS, "") or "实物复核完成").strip()
        inspector = str(first_value(data, INSPECTOR_FIELDS, "") or first_value(data, OPERATOR_FIELDS, "") or "实物复核员").strip()
        negative_markers = ("不通过", "不存在", "无损坏", "已修复", "撤销", "误报", "未见")
        positive_markers = ("通过", "确认", "属实", "仍存在", "依然", "合格", "有效")
        passed = any(marker in conclusion for marker in positive_markers) and not any(m in conclusion for m in negative_markers)
        # 显式布尔字段优先
        if data.get("passed") is True or data.get("复核通过") is True:
            passed = True
        if data.get("passed") is False or data.get("复核通过") is False:
            passed = False
        reins = task.setdefault("reinspection", {"status": REINSP_NONE, "granted_pages": [], "records": []})
        record = {
            "at": now_text(), "inspector": inspector, "conclusion": conclusion,
            "pages": target, "passed": passed,
            "note": str(first_value(data, ["备注", "note", "remark"], "") or ""),
        }
        reins.setdefault("records", []).append(record)
        if passed:
            reins["status"] = REINSP_PASSED
            granted = set(reins.get("granted_pages", [])) | set(target)
            reins["granted_pages"] = list(granted)
        else:
            reins["status"] = REINSP_REJECTED
        event = self._add_event(
            wf, "reinspection_done", actor=inspector, task_id=task["id"], order_id=task.get("order_id"),
            detail=f"实物复核：{conclusion}（页 {'、'.join(str(p) for p in target)}）→ {'通过，恢复依据' if passed else '不通过'}",
        )
        task.setdefault("events", []).append(event)
        return record, passed

    # ------------------------------------------------------------ 统一动作
    def task_action(self, task_ref: Any, action: str, body: dict[str, Any]) -> tuple[dict[str, Any] | None, str, dict[str, Any]]:
        data = unwrap_body(body)
        action = (action or str(data.get("action", ""))).strip()
        with store.edit_collection(COLLECTION_KEY, DEFAULT_WF) as wf:
            task = self.find_task(wf, task_ref)
            if task is None:
                return None, f"修复工序工单 {task_ref} 不存在", {}
            if action in ("领取", "claim", "认领"):
                ok, msg = self._claim(wf, task, data)
                return task, msg, {"ok": ok}
            if action in ("开工", "录入开工", "录入实际开工", "实际开工", "start"):
                ok, msg = self._start(wf, task, data)
                return task, msg, {"ok": ok}
            if action in ("登记结果", "录入结果", "登记修复结果", "录入实际修复结果", "登记实际修复结果", "result"):
                ok, msg, extra = self._register_result(wf, task, data)
                return task, msg, extra
            if action in ("申请实物复核", "申请复核", "request_reinspection"):
                task.setdefault("reinspection", {"status": REINSP_NONE, "granted_pages": [], "records": []})
                task["reinspection"]["status"] = REINSP_WAITING
                ev = self._add_event(wf, "reinspection_requested", task_id=task["id"],
                                     detail=f"工单 {task['工单编号']} 申请实物复核")
                task.setdefault("events", []).append(ev)
                return task, f"工单 {task['工单编号']} 已进入待实物复核", {"ok": True}
            if action in ("实物复核", "提交实物复核", "复核", "提交复核", "reinspect", "reinspection"):
                rec, passed = self._reinspect(wf, task, data)
                return task, f"实物复核完成：{rec['conclusion']}（{'通过' if passed else '不通过'}）", {"ok": True, "passed": passed}
            if action in ("完成", "完工", "完成修复", "complete"):
                if task.get("status") == TASK_STARTED:
                    task["status"] = TASK_DONE
                    ev = self._add_event(wf, "task_completed", task_id=task["id"],
                                         detail=f"工单 {task['工单编号']} 标记完成")
                    task.setdefault("events", []).append(ev)
                    return task, f"工单 {task['工单编号']} 已完成", {"ok": True}
                return task, f"工单当前状态为「{task.get('status')}」，需先录入开工", {"ok": False}
            if action in ("取消", "取消工单", "cancel"):
                task["status"] = TASK_CANCELLED
                ev = self._add_event(wf, "task_cancelled", task_id=task["id"], detail=f"工单 {task['工单编号']} 已取消")
                task.setdefault("events", []).append(ev)
                return task, f"工单 {task['工单编号']} 已取消", {"ok": True}
            return task, f"动作「{action}」不属于修复工序工单可执行范围", {"ok": False}

    def order_action(self, order_ref: Any, action: str, body: dict[str, Any]) -> tuple[dict[str, Any] | None, str]:
        data = unwrap_body(body)
        action = (action or str(data.get("action", ""))).strip()
        with store.edit_collection(COLLECTION_KEY, DEFAULT_WF) as wf:
            order = self.find_order(wf, order_ref)
            if order is None:
                return None, f"修复接收单 {order_ref} 不存在"
            if action in ("派工", "派发", "分派", "dispatch"):
                _, message, _ = self._dispatch(wf, order, data)
                return order, message
            if action in ("撤回接收单", "撤回", "cancel"):
                order["status"] = "已撤回"
                ev = self._add_event(wf, "order_withdrawn", order_id=order["id"],
                                     detail=f"接收单 {order['接收单号']} 被撤回（报告依据与工单记录保留）")
                order.setdefault("history", []).append(ev)
                return order, f"修复接收单 {order['接收单号']} 已撤回，历史记录与工单仍可查"
            return order, f"动作「{action}」不属于修复接收单可执行范围"

    # ------------------------------------------------------------ 工作台聚合
    def workbench(self, book: str | None = None, kind: str | None = None,
                  wf: dict[str, Any] | None = None) -> dict[str, Any]:
        wf = wf or self.workflow()
        damage_rows = store.rows("damage")
        book_rows = store.rows("book")
        books = {str(b.get("馆藏编号", "")) for b in book_rows if b.get("馆藏编号")}
        books |= {str(r.get("古籍编号", "")) for r in damage_rows if r.get("古籍编号")}
        books |= {str(o.get("古籍编号", "")) for o in wf["orders"] if o.get("古籍编号")}
        books |= {str(t.get("古籍编号", "")) for t in wf["tasks"] if t.get("古籍编号")}
        books.discard("")

        groups: list[dict[str, Any]] = []
        for book_no in sorted(books):
            if book and book_no != str(book):
                continue
            kind_names: list[str] = []
            for row in damage_rows:
                if str(row.get("古籍编号", "")) != book_no:
                    continue
                if row.get("status") not in ("已确认", "已撤回"):
                    continue
                kd = canonical_kind(row.get("损坏类型"))
                if kd not in kind_names:
                    kind_names.append(kd)
            for order in wf["orders"]:
                if str(order.get("古籍编号", "")) == book_no and order.get("损坏种类") not in kind_names:
                    kind_names.append(order["损坏种类"])
            for task in wf["tasks"]:
                if str(task.get("古籍编号", "")) == book_no and task.get("损坏种类") not in kind_names:
                    kind_names.append(task["损坏种类"])

            for kind_name in kind_names:
                if kind and kind_name != canonical_kind(kind):
                    continue
                groups.append(self._build_group(wf, book_no, kind_name, damage_rows))

        orders_view = [self.order_detail(o, wf) for o in sorted(wf["orders"], key=lambda o: o.get("id", 0), reverse=True)]
        claim_list = [self.task_summary(t) for t in wf["tasks"] if t.get("status") == TASK_PENDING]
        summary = {
            "books": len(books),
            "groups": len(groups),
            "orders": len(wf["orders"]),
            "pending_claim_tasks": sum(1 for t in wf["tasks"] if t.get("status") == TASK_PENDING),
            "claimed_tasks": sum(1 for t in wf["tasks"] if t.get("status") == TASK_CLAIMED),
            "started_tasks": sum(1 for t in wf["tasks"] if t.get("status") == TASK_STARTED),
            "done_tasks": sum(1 for t in wf["tasks"] if t.get("status") == TASK_DONE),
            "pending_pages": sum(len(g["pending_pages"]) for g in groups),
            "occupied_pages": sum(len(g["occupied_pages"]) for g in groups),
        }
        return {
            "ok": True,
            "books": sorted(books),
            "groups": groups,
            "orders": orders_view,
            "claim_list": claim_list,
            "summary": summary,
            "claim_list_path": "/api/repair-tasks/claim-list",
        }

    def _build_group(self, wf: dict[str, Any], book: str, kind: str, damage_rows: list[dict[str, Any]]) -> dict[str, Any]:
        reports = [
            r for r in damage_rows
            if str(r.get("古籍编号", "")) == book
            and canonical_kind(r.get("损坏类型")) == kind
            and r.get("status") in ("已确认", "已撤回")
        ]
        tasks = [t for t in wf["tasks"] if str(t.get("古籍编号", "")) == book and t.get("损坏种类") == kind]
        occupancy = self.occupancy_index(wf, book, kind)

        page_map: dict[Any, dict[str, Any]] = {}

        def page_entry(key: Any) -> dict[str, Any]:
            if key not in page_map:
                page_map[key] = {"page": key, "label": self._key_label(key), "sources": [], "tasks": []}
            return page_map[key]

        for report in reports:
            src = self.report_source(report)
            for key in all_keys(self.report_segments(report)):
                entry = page_entry(key)
                if not any(s["damage_id"] == src["damage_id"] for s in entry["sources"]):
                    entry["sources"].append(src)

        for task in tasks:
            summary = self.task_summary(task)
            for key in task.get("page_keys", []):
                entry = page_entry(key)
                if not any(t["id"] == summary["id"] for t in entry["tasks"]):
                    entry["tasks"].append({
                        "id": summary["id"], "工单编号": summary["工单编号"],
                        "接收单号": summary["接收单号"], "status": summary["status"],
                        "修复师": summary["修复师"], "页段": summary["页段"],
                    })

        page_rows = []
        occupied_pages: list[Any] = []
        pending_pages: list[Any] = []
        for key, entry in page_map.items():
            active_sources = [s for s in entry["sources"] if s["active"]]
            active_tasks = [t for t in entry["tasks"] if t["status"] in ACTIVE_TASK_STATUSES]
            entry["active_basis"] = bool(active_sources)
            entry["occupied"] = bool(active_tasks)
            if active_tasks:
                occupied_pages.append(key)
                masters = "、".join(sorted({t["修复师"] for t in active_tasks if t.get("修复师")}))
                if not active_sources:
                    entry["state"] = "依据失效·待实物复核"
                elif any(t["status"] == TASK_STARTED for t in active_tasks):
                    entry["state"] = f"已开工（{masters}）" if masters else "已开工"
                elif any(t["status"] == TASK_CLAIMED for t in active_tasks):
                    entry["state"] = f"已领取（{masters}）" if masters else "已领取"
                else:
                    entry["state"] = "已派工·待领取"
            elif active_sources:
                pending_pages.append(key)
                entry["state"] = "待受理"
            else:
                entry["state"] = "报告已撤回·依据失效"
            page_rows.append(entry)

        def sort_key(item: dict[str, Any]) -> tuple[bool, Any]:
            key = item["page"]
            return (not isinstance(key, int), key if isinstance(key, int) else str(key))

        page_rows.sort(key=sort_key)
        occupied_pages.sort(key=lambda k: (not isinstance(k, int), k if isinstance(k, int) else str(k)))
        pending_pages.sort(key=lambda k: (not isinstance(k, int), k if isinstance(k, int) else str(k)))

        items = []
        for order in [o for o in wf["orders"] if str(o.get("古籍编号", "")) == book and o.get("损坏种类") == kind]:
            detail = self.order_detail(order, wf)
            items.append({
                "order_id": order["id"],
                "接收单号": order["接收单号"],
                "申请编号": order["申请编号"],
                "status": order["status"],
                "受理范围": order.get("受理范围"),
                "created_at": order.get("created_at"),
                "applicant": order.get("applicant"),
                "报告来源": detail["source_reports"],
                "tasks": detail["tasks"],
                "overlap_links": order.get("overlap_links", []),
                "remaining_pages": detail["remaining_pages"],
                "dispatch_plan": detail["dispatch_plan"],
                "can_dispatch": order["status"] == ORDER_PENDING_DISPATCH,
                "claim_list_path": "/api/repair-tasks/claim-list",
            })
        items.sort(key=lambda it: it["order_id"])

        raw_types = [r.get("损坏类型", "") for r in reports if r.get("损坏类型")]
        display_type = max(set(raw_types), key=raw_types.count) if raw_types else kind
        return {
            "古籍编号": book,
            "损坏种类": kind,
            "损坏类型": display_type,
            "pages": page_rows,
            "page_count": len(page_rows),
            "pending_pages": pending_pages,
            "occupied_pages": occupied_pages,
            "reports": [self.report_source(r) for r in reports],
            "items": items,
        }

    @staticmethod
    def _key_label(key: Any) -> str:
        return f"{key}页" if isinstance(key, int) else str(key)

    # ------------------------------------------------------------ 示例场景
    def seed_demo_scenario(self, reset: bool = False) -> dict[str, Any]:
        """载入题目中的 BK-0001 经典场景（幂等）：

        R1 报告 BK-0001 虫蛀 10-13 页 → 接收单 O1 → 派工 T1 → 甲师傅领取并开工；
        R2 报告 BK-0001 虫蛀 12-16 页（后确认）→ 接收单 O2 → 派工 T2(14-16 待领取)，
        12-13 页关联 T1，不重复发工单。R1 的撤回由工作台/损坏报告动作触发，
        以便演练撤回后的依据重算与实物复核判定。
        """
        with store.edit("damage"):
            damage_rows = store.rows("damage")

            def ensure_report(no: str, page_text: str, start: int, end: int, created: str) -> dict[str, Any]:
                existing = next((r for r in damage_rows if str(r.get("报告编号", "")) == no), None)
                if existing:
                    return existing
                new_id = max((int(r.get("id", 0)) for r in damage_rows), default=0) + 1
                segments = parse_segments(page_text)
                report = {
                    "id": new_id, "status": "已确认", "pending": False, "abnormal": False,
                    "古籍编号": "BK-0001", "损坏类型": "虫蛀", "发现日期": created,
                    "发现人": "李芳", "紧急程度": "高", "处理措施": "已发起修复接收", "修复状态": "受理中",
                    "报告编号": no, "页段": page_text, "损坏种类": "虫蛀",
                    "起始页": start, "结束页": end, "页段明细": segments,
                    "demo": True,
                }
                damage_rows.append(report)
                return report

            r1 = ensure_report("DM-DEMO-R1", "10-13页", 10, 13, "2026-11-20")
            r2 = ensure_report("DM-DEMO-R2", "12-16页", 12, 16, "2026-12-03")

        with store.edit_collection(COLLECTION_KEY, DEFAULT_WF) as wf:
            if reset:
                wf["orders"] = []
                wf["tasks"] = []
                wf["events"] = []
                wf["seq"] = {"order": 0, "task": 0, "event": 0}
            return self._seed_inline(wf, r1, r2)

    def _seed_inline(self, wf: dict[str, Any], r1: dict[str, Any], r2: dict[str, Any]) -> dict[str, Any]:
        o1 = self._find_idempotent_order(wf, "demo-o1-key", "SQ-DEMO-01", None)
        if o1 is None:
            wf["seq"]["order"] += 1
            oid = wf["seq"]["order"]
            o1 = {
                "id": oid, "接收单号": f"JS-{year_text()}-{oid:04d}", "申请编号": "SQ-DEMO-01",
                "idempotency_key": "demo-o1-key", "damage_id": r1["id"],
                "报告编号": "DM-DEMO-R1", "古籍编号": "BK-0001", "损坏类型": "虫蛀",
                "损坏种类": "虫蛀", "受理范围": "10-13页",
                "scope_segments": parse_segments("10-13页"), "scope_keys": [10, 11, 12, 13],
                "applicant": "王明", "remark": "示例场景：首批虫蛀页", "status": ORDER_PENDING_DISPATCH,
                "created_at": "2026-11-21 09:00:00", "dispatched_at": None,
                "task_ids": [], "overlap_links": [], "history": [], "demo": True,
            }
            ev = self._add_event(wf, "order_created", actor="王明", order_id=oid,
                                  detail="示例：按 DM-DEMO-R1 开具接收单", at="2026-11-21 09:00:00")
            o1["history"].append(ev)
            wf["orders"].append(o1)
            self._dispatch(wf, o1, {"修复师": "受理台", "at": "2026-11-21 10:00:00"})
            t1 = wf["tasks"][-1]
            # 派工事件时间用当前时间无妨；领取与开工固定到示例时间。
            self._claim(wf, t1, {"修复师": "甲师傅"})
            t1["claimed_at"] = "2026-11-22 09:10:00"
            self._start(wf, t1, {"修复师": "甲师傅", "开工时间": "2026-11-22 09:30:00", "备注": "逐页补洞，先处理虫蛀最严重的页"})
            t1["started_at"] = "2026-11-22 09:30:00"

        o2 = self._find_idempotent_order(wf, "demo-o2-key", "SQ-DEMO-02", None)
        if o2 is None:
            wf["seq"]["order"] += 1
            oid = wf["seq"]["order"]
            o2 = {
                "id": oid, "接收单号": f"JS-{year_text()}-{oid:04d}", "申请编号": "SQ-DEMO-02",
                "idempotency_key": "demo-o2-key", "damage_id": r2["id"],
                "报告编号": "DM-DEMO-R2", "古籍编号": "BK-0001", "损坏类型": "虫蛀",
                "损坏种类": "虫蛀", "受理范围": "12-16页",
                "scope_segments": parse_segments("12-16页"), "scope_keys": [12, 13, 14, 15, 16],
                "applicant": "王明", "remark": "示例场景：复查新确认虫蛀页", "status": ORDER_PENDING_DISPATCH,
                "created_at": "2026-12-04 14:00:00", "dispatched_at": None,
                "task_ids": [], "overlap_links": [], "history": [], "demo": True,
            }
            ev = self._add_event(wf, "order_created", actor="王明", order_id=oid,
                                  detail="示例：按 DM-DEMO-R2 开具接收单", at="2026-12-04 14:00:00")
            o2["history"].append(ev)
            wf["orders"].append(o2)
            self._dispatch(wf, o2, {"修复师": "受理台"})

        return {
            "ok": True,
            "message": "已载入 BK-0001 示例场景：DM-DEMO-R1(10-13) 已派工并由甲师傅开工；DM-DEMO-R2(12-16) 已接收派工，12-13 关联甲师傅在修工单，14-16 生成待领取工单",
            "orders": [self.order_detail(o, wf) for o in wf["orders"] if o.get("demo")],
            "workbench": self.workbench("BK-0001", "虫蛀", wf),
        }


intake_flow = IntakeFlowService()
