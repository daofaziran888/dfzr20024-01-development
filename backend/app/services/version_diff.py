"""版本比对领域服务：异文条数验证，关联古籍。"""
from __future__ import annotations
from typing import Any

from app.services.base import BaseModuleService


class VersionDiffService(BaseModuleService):
    MODULE = "version_diff"
    ENTITY = "比对记录"
    OPERATION_TERM = "提交确认"
    ACTION_HOLD = None
    LIST_FIELDS = ["古籍编号", "对照版本", "异文条数", "校勘结论", "比对日期", "校勘人", "备注"]
    REQUIRED_FIELDS = ["古籍编号", "对照版本", "校勘结论"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"提交确认": "待确认", "提交比对记录": "已确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回记录"]