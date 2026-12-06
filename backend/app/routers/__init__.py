"""业务路由汇总：接单流程专用路由优先注册，其余模块共用一套资源路由。"""
from __future__ import annotations

from app.routers import cross_module, intake_flow, resource

# 顺序即匹配顺序：intake_flow 内有 /api/intake/...、/api/repair-tasks/... 等
# 固定路径，必须先于 resource 的 /api/{module}/{entry_id} 动态路由注册。
ROUTERS = [intake_flow, cross_module, resource]
