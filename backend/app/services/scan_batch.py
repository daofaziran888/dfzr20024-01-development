"""扫描批次领域服务：分辨率和页数验证，关联古籍。"""
from __future__ import annotations
from typing import Any

from app.services.base import BaseModuleService


class ScanBatchService(BaseModuleService):
    MODULE = "scan_batch"
    ENTITY = "扫描批"
    OPERATION_TERM = "提交确认"
    ACTION_HOLD = None
    LIST_FIELDS = ["古籍编号", "扫描页数", "分辨率", "文件格式", "扫描日期", "设备编号", "操作员"]
    REQUIRED_FIELDS = ["古籍编号", "扫描页数", "分辨率"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"提交确认": "待确认", "提交扫描批": "已确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回记录"]