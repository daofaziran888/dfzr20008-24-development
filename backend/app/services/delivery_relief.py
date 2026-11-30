"""助餐接替清单领域服务：清单本身的通用 CRUD 骨架由基类复用。

领取、释放、回执、改派、照护计划核实等状态流转全部放在
``app.services.meal_relief.MealReliefService``，路由层不做业务判断。
"""
from __future__ import annotations

from app.services.base import BaseModuleService


class DeliveryReliefService(BaseModuleService):
    MODULE = "delivery_relief"
    ENTITY = "接替清单"
    OPERATION_TERM = "确认接替"
    LIST_FIELDS = [
        "片区", "交付期限", "原配送时段", "原配送员",
        "接替状态", "接替配送员", "有效送达结果",
        "登记编号", "负责人", "生效版本", "备注说明",
    ]
    REQUIRED_FIELDS = ["片区", "交付期限"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"确认接替": "已确认", "提交确认": "待确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = []
