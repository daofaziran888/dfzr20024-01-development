"""应急方案领域服务。"""
from __future__ import annotations
from app.services.base import BaseModuleService

class EmergencyService(BaseModuleService):
    MODULE = "emergency"
    ENTITY = "应急记录"
    OPERATION_TERM = "提交确认"
    ACTION_HOLD = None
    LIST_FIELDS = ["方案名称", "适用场景", "演练日期", "参与人员", "演练评估", "更新日期", "负责人"]
    REQUIRED_FIELDS = ["方案名称", "适用场景", "负责人"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"提交确认": "待确认", "提交应急记录": "已确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回记录"]