"""编目扩展领域服务。"""
from __future__ import annotations
from app.services.base import BaseModuleService

class CatalogService(BaseModuleService):
    MODULE = "catalog"
    ENTITY = "编目条目"
    OPERATION_TERM = "提交确认"
    ACTION_HOLD = None
    LIST_FIELDS = ["古籍编号", "分类号", "主题词", "摘要", "编目员", "编目日期", "审核人"]
    REQUIRED_FIELDS = ["古籍编号", "分类号", "主题词"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"提交确认": "待确认", "提交编目条目": "已确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回记录"]