"""缩微拍摄领域服务。"""
from __future__ import annotations
from app.services.base import BaseModuleService

class MicrofilmService(BaseModuleService):
    MODULE = "microfilm"
    ENTITY = "缩微胶卷"
    OPERATION_TERM = "提交确认"
    ACTION_HOLD = None
    LIST_FIELDS = ["古籍编号", "胶卷编号", "拍摄帧数", "拍摄日期", "摄影师", "质检结果", "备注"]
    REQUIRED_FIELDS = ["古籍编号", "胶卷编号", "拍摄帧数"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"提交确认": "待确认", "提交缩微胶卷": "已确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回记录"]