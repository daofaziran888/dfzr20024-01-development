"""数字发布领域服务：dag-graph流程可视化，关联古籍、扫描批次。"""
from __future__ import annotations
from typing import Any

from app.services.base import BaseModuleService
from app.store import store


class PublishService(BaseModuleService):
    MODULE = "publish"
    ENTITY = "数字版本"
    OPERATION_TERM = "提交确认"
    ACTION_HOLD = None
    LIST_FIELDS = ["古籍编号", "文件大小", "开放范围", "发布平台", "发布人", "发布日期", "审核状态"]
    REQUIRED_FIELDS = ["古籍编号", "文件大小", "开放范围"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"提交确认": "待确认", "提交数字版本": "已确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回记录"]

    def dag_graph(self) -> dict[str, Any]:
        """返回数字发布流程DAG图数据。"""
        rows = store.rows(self.MODULE)
        # 构建流程节点和边
        nodes = [
            {"id": "book", "label": "古籍登记", "type": "source"},
            {"id": "restore", "label": "修复工序", "type": "process"},
            {"id": "paper_test", "label": "纸页检测", "type": "process"},
            {"id": "scan", "label": "扫描批次", "type": "process"},
            {"id": "version_diff", "label": "版本比对", "type": "process"},
            {"id": "qaqc", "label": "质量审核", "type": "gate", "desc": "审核状态决定是否发布"},
            {"id": "publish", "label": "数字发布", "type": "sink"},
            {"id": "feedback", "label": "读者反馈", "type": "feedback_loop"},
        ]
        edges = [
            {"from": "book", "to": "restore"},
            {"from": "restore", "to": "paper_test"},
            {"from": "paper_test", "to": "scan"},
            {"from": "scan", "to": "version_diff"},
            {"from": "version_diff", "to": "qaqc"},
            {"from": "qaqc", "to": "publish"},
            {"from": "publish", "to": "feedback"},
            {"from": "feedback", "to": "book", "label": "勘误反馈"},
        ]
        # 各阶段统计
        stage_counts = {
            "book": len(store.rows("book")),
            "restore": len(store.rows("restore")),
            "paper_test": len(store.rows("paper_test")),
            "scan": len(store.rows("scan_batch")),
            "version_diff": len(store.rows("version_diff")),
            "publish": len(rows),
            "feedback": len(store.rows("feedback")),
        }
        return {"nodes": nodes, "edges": edges, "stage_counts": stage_counts}

    def domain_snapshot(self) -> dict[str, Any]:
        rows = store.rows(self.MODULE)
        by_status = {
            status: sum(1 for row in rows if row.get("status") == status)
            for status in self.STATUS_ORDER
        }
        return {
            "module": self.MODULE, "entity": self.ENTITY,
            "artifact": f"{self.ENTITY}状态记录", "count": len(rows),
            "by_status": by_status, "abnormal": sum(1 for r in rows if r.get("abnormal")),
            "dag": self.dag_graph(),
        }