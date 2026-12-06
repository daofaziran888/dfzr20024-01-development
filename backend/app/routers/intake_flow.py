"""修复接收工作台与修复工序接单路由。

路径约定（主路径）：
- GET  /api/intake/workbench            按古籍/损坏种类聚合的受理工作台
- GET  /api/intake/orders               修复接收单列表
- POST /api/intake/orders               选中已确认损坏报告发起修复接收（幂等）
- GET  /api/intake/orders/{id}          接收单详情（受理范围/来源/工单/剩余页）
- POST /api/intake/orders/{id}/dispatch 派工，生成页段工单（占用去重）
- POST /api/intake/orders/{id}/actions  接收单动作（派工/撤回）
- GET  /api/repair-tasks                修复工序页段工单列表
- GET  /api/repair-tasks/claim-list     接单列表（待领取）
- GET  /api/repair-tasks/{id}           工单详情（开工记录/依据判定/事件流）
- GET  /api/repair-tasks/{id}/events    工单审计事件
- POST /api/repair-tasks/{id}/claim     领取页段
- POST /api/repair-tasks/{id}/start     录入实际开工
- POST /api/repair-tasks/{id}/results   登记实际修复结果（失据页阻断）
- POST /api/repair-tasks/{id}/reinspect 实物复核结论
- POST /api/repair-tasks/{id}/actions   统一动作入口

同一批能力同时注册了多组历史/别名路径（acceptance、receive、work-orders 等），
业务错误一律按平台约定返回 HTTP 200 + ``{ok:false, message}``。
"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Body, Request

from app.services.damage import DamageService
from app.services.intake_flow import intake_flow

router = APIRouter(prefix="/api", tags=["修复接收工作台"])

damage_svc = DamageService()


def _query(request: Request, *names: str) -> str | None:
    for name in names:
        value = request.query_params.get(name)
        if value and value.strip():
            return value.strip()
    return None


def _page_params(request: Request) -> tuple[int, int]:
    try:
        page = max(1, int(request.query_params.get("page", "1")))
    except ValueError:
        page = 1
    try:
        size = min(200, max(1, int(request.query_params.get("size", "20"))))
    except ValueError:
        size = 20
    return page, size


# ---------------------------------------------------------------- 工作台
def workbench(request: Request) -> dict[str, Any]:
    book = _query(request, "古籍编号", "book_no", "bookNo", "book_id", "bookId", "book", "古籍")
    kind = _query(request, "损坏类型", "损坏种类", "damage_type", "damageType", "kind")
    return intake_flow.workbench(book=book, kind=kind)


router.add_api_route("/intake/workbench", workbench, methods=["GET"])
router.add_api_route("/intake/board", workbench, methods=["GET"])
router.add_api_route("/acceptance/workbench", workbench, methods=["GET"])
router.add_api_route("/receive/workbench", workbench, methods=["GET"])
router.add_api_route("/repair-intake/workbench", workbench, methods=["GET"])
router.add_api_route("/intake-orders/workbench", workbench, methods=["GET"])


# ---------------------------------------------------------------- 接收单列表/创建
def list_orders(request: Request) -> dict[str, Any]:
    page, size = _page_params(request)
    book = _query(request, "古籍编号", "book_no", "bookNo", "book", "book_id", "bookId")
    status = _query(request, "status", "状态")
    items, total = intake_flow.list_orders(book=book, status=status, page=page, size=size)
    return {"ok": True, "items": items, "total": total, "page": page, "size": size}


def create_order(body: dict[str, Any] = Body(default_factory=dict)) -> dict[str, Any]:
    order, message, replayed = intake_flow.create_order(body)
    if order is None:
        return {"ok": False, "message": message}
    return {
        "ok": True,
        "message": message,
        "entry": order,
        "order": order,
        "接收单": order,
        "idempotent_replay": replayed,
        "replayed": replayed,
    }


def get_order(ref: str) -> dict[str, Any]:
    order = intake_flow.get_order(ref)
    if order is None:
        return {"ok": False, "message": f"修复接收单 {ref} 不存在"}
    detail = intake_flow.order_detail(order)
    return {"ok": True, "message": "修复接收单详情", "order": detail, "接收单": detail, "entry": detail}


def dispatch_order(ref: str, body: dict[str, Any] = Body(default_factory=dict)) -> dict[str, Any]:
    order, message, tasks = intake_flow.dispatch_order(ref, body)
    if order is None:
        return {"ok": False, "message": message}
    return {
        "ok": True,
        "message": message,
        "order": intake_flow.order_detail(order),
        "tasks": [intake_flow.task_summary(t) for t in tasks],
    }


def order_actions(ref: str, body: dict[str, Any] = Body(default_factory=dict)) -> dict[str, Any]:
    action = str(body.get("action", "")).strip()
    order, message = intake_flow.order_action(ref, action, body)
    if order is None:
        return {"ok": False, "message": message}
    return {"ok": True, "message": message, "order": intake_flow.order_detail(order), "entry": order}


for path in ("/intake/orders", "/intake-orders", "/acceptance/orders", "/receive/orders",
             "/repair-intake/orders", "/intake-order", "/intake_orders"):
    router.add_api_route(path, list_orders, methods=["GET"])
    router.add_api_route(path, create_order, methods=["POST"])

# 通用风格的 /api/intake 集合入口
router.add_api_route("/intake", list_orders, methods=["GET"])
router.add_api_route("/intake", create_order, methods=["POST"])
router.add_api_route("/acceptance", list_orders, methods=["GET"])
router.add_api_route("/acceptance", create_order, methods=["POST"])
router.add_api_route("/receive", list_orders, methods=["GET"])
router.add_api_route("/receive", create_order, methods=["POST"])

for prefix in ("/intake/orders", "/intake-orders", "/acceptance/orders", "/receive/orders",
               "/repair-intake/orders", "/intake-order", "/intake_orders"):
    router.add_api_route(f"{prefix}/{{ref}}", get_order, methods=["GET"])
    router.add_api_route(f"{prefix}/{{ref}}/dispatch", dispatch_order, methods=["POST"])
    router.add_api_route(f"{prefix}/{{ref}}/actions", order_actions, methods=["POST"])

# 通用资源风格 /api/intake/{id} 与 /api/intake/{id}/actions
router.add_api_route("/intake/{ref}", get_order, methods=["GET"])
router.add_api_route("/intake/{ref}/actions", order_actions, methods=["POST"])
router.add_api_route("/acceptance/{ref}", get_order, methods=["GET"])
router.add_api_route("/acceptance/{ref}/actions", order_actions, methods=["POST"])


# ---------------------------------------------------------------- 工单/接单列表
def list_tasks(request: Request) -> dict[str, Any]:
    page, size = _page_params(request)
    items, total = intake_flow.list_tasks(
        book=_query(request, "古籍编号", "book_no", "bookNo", "book"),
        status=_query(request, "status", "状态"),
        order_id=_query(request, "order_id", "orderId", "order", "接收单号", "order_no"),
        master=_query(request, "修复师", "master", "repairer", "repairer_name"),
        kind=_query(request, "损坏类型", "损坏种类", "kind", "damage_type", "damageType"),
        page=page, size=size,
    )
    return {"ok": True, "items": [intake_flow.task_summary(t) for t in items],
            "total": total, "page": page, "size": size}


def claim_list(request: Request) -> dict[str, Any]:
    book = _query(request, "古籍编号", "book_no", "bookNo", "book")
    items = intake_flow.claim_list(book=book)
    return {"ok": True, "items": items, "total": len(items), "claim_list": items}


def get_task(ref: str) -> dict[str, Any]:
    task = intake_flow.get_task(ref)
    if task is None:
        return {"ok": False, "message": f"修复工序工单 {ref} 不存在"}
    detail = intake_flow.task_summary(task)
    detail["events"] = task.get("events", [])
    detail["result_records"] = task.get("result_records", [])
    detail["reinspection_detail"] = task.get("reinspection", {})
    detail["readiness"] = intake_flow.task_readiness(task)
    detail["full_task"] = task
    return {"ok": True, "message": "修复工序工单详情", "task": detail, "entry": detail}


def task_events(ref: str) -> dict[str, Any]:
    task = intake_flow.get_task(ref)
    if task is None:
        return {"ok": False, "message": f"修复工序工单 {ref} 不存在"}
    return {"ok": True, "items": task.get("events", []), "events": task.get("events", []),
            "start_record": task.get("start_record")}


def claim_task(ref: str, body: dict[str, Any] = Body(default_factory=dict)) -> dict[str, Any]:
    task, message, ok = intake_flow.claim_task(ref, body)
    if task is None:
        return {"ok": False, "message": message}
    return {"ok": ok, "message": message, "task": intake_flow.task_summary(task), "entry": task}


def start_task(ref: str, body: dict[str, Any] = Body(default_factory=dict)) -> dict[str, Any]:
    task, message, ok = intake_flow.start_task(ref, body)
    if task is None:
        return {"ok": False, "message": message}
    return {"ok": ok, "message": message, "task": intake_flow.task_summary(task), "entry": task,
            "start_record": task.get("start_record")}


def register_result(ref: str, body: dict[str, Any] = Body(default_factory=dict)) -> dict[str, Any]:
    task, message, extra = intake_flow.register_result(ref, body)
    if task is None:
        return {"ok": False, "message": message}
    ok = bool(extra.get("ok", True))
    return {"ok": ok, "message": message, "task": intake_flow.task_summary(task),
            "entry": task, **{k: v for k, v in extra.items() if k != "ok"}}


def reinspect(ref: str, body: dict[str, Any] = Body(default_factory=dict)) -> dict[str, Any]:
    task, message = intake_flow.submit_reinspection(ref, body)
    if task is None:
        return {"ok": False, "message": message}
    return {"ok": True, "message": message, "task": intake_flow.task_summary(task), "entry": task}


def request_reinspect(ref: str, body: dict[str, Any] = Body(default_factory=dict)) -> dict[str, Any]:
    task, message = intake_flow.request_reinspection(ref, body)
    if task is None:
        return {"ok": False, "message": message}
    return {"ok": True, "message": message, "task": intake_flow.task_summary(task), "entry": task}


def task_actions(ref: str, body: dict[str, Any] = Body(default_factory=dict)) -> dict[str, Any]:
    action = str(body.get("action", "")).strip()
    task, message, extra = intake_flow.task_action(ref, action, body)
    if task is None:
        return {"ok": False, "message": message}
    ok = bool(extra.get("ok", True))
    return {"ok": ok, "message": message, "task": intake_flow.task_summary(task), "entry": task, **extra}


TASK_PREFIXES = ("/repair-tasks", "/repair_tasks", "/repair-task", "/repair_task",
                 "/work-orders", "/repair-jobs", "/tasks")
# 静态路径必须先于 {ref} 注册（add_api_route 按注册顺序匹配）。
for prefix in TASK_PREFIXES:
    router.add_api_route(f"{prefix}/claim-list", claim_list, methods=["GET"])
    router.add_api_route(prefix, list_tasks, methods=["GET"])
    router.add_api_route(f"{prefix}/{{ref}}", get_task, methods=["GET"])
    router.add_api_route(f"{prefix}/{{ref}}/events", task_events, methods=["GET"])
    router.add_api_route(f"{prefix}/{{ref}}/claim", claim_task, methods=["POST"])
    router.add_api_route(f"{prefix}/{{ref}}/start", start_task, methods=["POST"])
    router.add_api_route(f"{prefix}/{{ref}}/results", register_result, methods=["POST"])
    router.add_api_route(f"{prefix}/{{ref}}/result", register_result, methods=["POST"])
    router.add_api_route(f"{prefix}/{{ref}}/reinspect", reinspect, methods=["POST"])
    router.add_api_route(f"{prefix}/{{ref}}/reinspection", reinspect, methods=["POST"])
    router.add_api_route(f"{prefix}/{{ref}}/request-reinspection", request_reinspect, methods=["POST"])
    router.add_api_route(f"{prefix}/{{ref}}/actions", task_actions, methods=["POST"])

# 修复工序（restore）页面可能直接从既有模块进入接单列表，提供同名别名入口。
router.add_api_route("/restore/claim-list", claim_list, methods=["GET"])
router.add_api_route("/restore/page-tasks", list_tasks, methods=["GET"])
router.add_api_route("/restore/page-tasks/{ref}", get_task, methods=["GET"])
router.add_api_route("/restore/page-tasks/{ref}/claim", claim_task, methods=["POST"])
router.add_api_route("/restore/page-tasks/{ref}/start", start_task, methods=["POST"])
router.add_api_route("/restore/page-tasks/{ref}/results", register_result, methods=["POST"])
router.add_api_route("/restore/page-tasks/{ref}/actions", task_actions, methods=["POST"])

# 已确认损坏报告清单（发起接收时选择报告用），带页段归一化字段。
def confirmed_damage(request: Request) -> dict[str, Any]:
    book = _query(request, "古籍编号", "book_no", "bookNo", "book")
    rows = damage_svc.confirmed_reports(book_no=book)
    items = [r for r in rows if r.get("status") == "已确认"]
    return {"ok": True, "items": items, "total": len(items)}


router.add_api_route("/damage/confirmed", confirmed_damage, methods=["GET"])


# ---------------------------------------------------------------- 报告撤回别名
def withdraw_damage(ref: str, body: dict[str, Any] = Body(default_factory=dict)) -> dict[str, Any]:
    from app.store import store

    rows = store.rows("damage")
    entry_id: int | None = None
    if str(ref).isdigit():
        entry_id = int(ref)
    else:
        hit = next((r for r in rows if str(r.get("报告编号", "")) == str(ref)), None)
        if hit is not None:
            entry_id = int(hit["id"])
    if entry_id is None:
        return {"ok": False, "message": f"损坏报告 {ref} 不存在"}
    entry, message = damage_svc.run_action(entry_id, "撤回记录")
    if entry is None:
        return {"ok": False, "message": message}
    return {"ok": True, "message": f"损坏报告 {entry.get('报告编号')} 已撤回，报告编号与页段依据保留", "entry": entry}


router.add_api_route("/damage/{ref}/withdraw", withdraw_damage, methods=["POST"])
router.add_api_route("/damage/{ref}/撤回", withdraw_damage, methods=["POST"])


# ---------------------------------------------------------------- 审计事件 / 示例
def list_events(request: Request) -> dict[str, Any]:
    task_id = _query(request, "task_id", "task")
    limit = int(request.query_params.get("limit", "200") or "200")
    return {"ok": True, "items": intake_flow.events(task_id=task_id, limit=limit),
            "events": intake_flow.events(task_id=task_id, limit=limit)}


router.add_api_route("/intake/events", list_events, methods=["GET"])
router.add_api_route("/repair-events", list_events, methods=["GET"])


def demo_scenario(body: dict[str, Any] = Body(default_factory=dict)) -> dict[str, Any]:
    reset = bool(body.get("reset"))
    result = intake_flow.seed_demo_scenario(reset=reset)
    return result


router.add_api_route("/intake/demo-scenario", demo_scenario, methods=["POST"])
router.add_api_route("/intake/demo", demo_scenario, methods=["POST"])
