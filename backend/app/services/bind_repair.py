"""装帧修复领域服务。"""
from __future__ import annotations
from app.services.base import BaseModuleService

class BindRepairService(BaseModuleService):
    MODULE = "bind_repair"
    ENTITY = "装帧记录"
    OPERATION_TERM = "提交确认"
    ACTION_HOLD = None
    LIST_FIELDS = ["古籍编号", "装帧类型", "修复材料", "修复工艺", "修复师", "完成日期", "验收人"]
    REQUIRED_FIELDS = ["古籍编号", "装帧类型", "修复师"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"提交确认": "待确认", "提交装帧记录": "已确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回记录"]