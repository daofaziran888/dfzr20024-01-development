"""读者反馈领域服务。"""
from __future__ import annotations
from app.services.base import BaseModuleService

class FeedbackService(BaseModuleService):
    MODULE = "feedback"
    ENTITY = "反馈记录"
    OPERATION_TERM = "提交确认"
    ACTION_HOLD = None
    LIST_FIELDS = ["古籍编号", "反馈内容", "反馈人", "反馈日期", "处理人", "处理结果", "备注"]
    REQUIRED_FIELDS = ["古籍编号", "反馈内容", "反馈人"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"提交确认": "待确认", "提交反馈记录": "已确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回记录"]