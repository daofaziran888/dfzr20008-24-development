"""接替配送员领域服务：登记愿意承接片区的配送员，通用 CRUD 骨架由基类复用。"""
from __future__ import annotations

from app.services.base import BaseModuleService


class DeliveryRiderService(BaseModuleService):
    MODULE = "delivery_rider"
    ENTITY = "接替配送员"
    OPERATION_TERM = "确认在岗"
    LIST_FIELDS = [
        "配送员姓名", "承接片区", "在岗状态",
        "登记编号", "负责人", "生效版本", "备注说明",
    ]
    REQUIRED_FIELDS = ["配送员姓名", "承接片区"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"确认在岗": "已确认", "提交确认": "待确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = []
