"""保险登记领域服务：起保/到期日期验证。"""
from __future__ import annotations
from datetime import datetime
from typing import Any

from app.services.base import BaseModuleService


class InsuranceService(BaseModuleService):
    MODULE = "insurance"
    ENTITY = "保险单"
    OPERATION_TERM = "提交确认"
    ACTION_HOLD = None
    LIST_FIELDS = ["古籍编号", "保险公司", "保额", "起保日期", "到期日期", "保费", "经办人"]
    REQUIRED_FIELDS = ["古籍编号", "保险公司", "保额"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"提交确认": "待确认", "提交保险单": "已确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回记录"]