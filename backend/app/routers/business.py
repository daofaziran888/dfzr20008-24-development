"""跨模块业务接口：真实数据流、角色看板、业务规则查询。"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Query

from app.business import (
    agency_referral_to_care_plan,
    assign_device_to_elder,
    assign_volunteer,
    cancel_meal_relief,
    check_care_level_escalation,
    community_manager_dashboard,
    determine_care_level,
    emergency_rescue_with_notify,
    evaluate_rehab_progress,
    find_meal_relief_candidates,
    health_manager_dashboard,
    link_health_file_to_elder,
    lookup_relief_archive,
    nurse_dashboard,
    plan_meal_from_care,
    rate_clean_service,
    rate_meal_service,
    reassign_meal_relief_rider,
    reassign_open_meal_relief,
    record_fund_with_eval,
    record_meal_original_receipt,
    record_meal_relief_delivery,
    record_mental_care_with_health,
    release_relief_occupancy,
    request_care_plan_home_verification,
    return_device,
    schedule_cleaning_from_care,
    schedule_health_check_from_file,
    schedule_home_visit_from_care_plan,
    schedule_medicine_from_health,
    schedule_rehab_from_care,
    update_health_from_check,
    verify_care_plan_meal_delivery,
    verify_medication_adherence,
    visit_feedback_to_health,
    claim_meal_relief,
)

router = APIRouter(prefix="/api/business", tags=["跨模块业务"])


# ============================================================================
# 链 1：老人档案 → 健康档案 → 照护计划
# ============================================================================

@router.post("/link-health-to-elder")
def api_link_health_to_elder(elder_id: int, health_file_id: int) -> dict[str, Any]:
    """将健康档案关联到老人并推荐照护等级。"""
    return link_health_file_to_elder(elder_id, health_file_id)


@router.post("/determine-care-level")
def api_determine_care_level(
    elder_id: int,
    health_file_id: int,
) -> dict[str, Any]:
    """自动判定照护等级。"""
    return determine_care_level(auto=True, elder_id=elder_id, health_file_id=health_file_id)


# ============================================================================
# 链 2：照护计划 → 上门探访 → 健康档案
# ============================================================================

@router.post("/schedule-home-visit")
def api_schedule_home_visit(
    care_plan_id: int,
    visit_date: str = Query(description="探访日期"),
    visitor: str = Query(description="探访人"),
) -> dict[str, Any]:
    """从照护计划生成上门探访。"""
    return schedule_home_visit_from_care_plan(care_plan_id, visit_date, visitor)


@router.post("/visit-feedback-to-health")
def api_visit_feedback(
    visit_id: int,
    health_file_id: int,
    mental_state: str = Query(description="精神状态"),
    self_care: str = Query(description="生活自理"),
    abnormal_signs: str = Query(default="", description="异常体征"),
) -> dict[str, Any]:
    """探访结果回写健康档案。"""
    return visit_feedback_to_health(visit_id, health_file_id, mental_state, self_care, abnormal_signs)


# ============================================================================
# 链 3：照护计划 → 助餐配送
# ============================================================================

@router.post("/plan-meal")
def api_plan_meal(
    care_plan_id: int,
    meal_type: str = Query(description="餐食类型"),
    delivery_addr: str = Query(description="配送地址"),
    delivery_time: str = Query(description="送达时间"),
    elder_id: int | None = Query(default=None, description="关联老人ID"),
) -> dict[str, Any]:
    """从照护计划创建助餐配送单。"""
    return plan_meal_from_care(care_plan_id, meal_type, delivery_addr, delivery_time, elder_id)


# ----------------------------------------------------------------------------
# 助餐配送接替工作台
# ----------------------------------------------------------------------------

@router.get("/meal-relief/candidates")
def api_relief_candidates(
    area: str = Query(description="片区，只返回愿意承接该片区的结果"),
    deadline: str | None = Query(default=None, description="交付期限上限"),
    rider_id: int | None = Query(default=None, description="查询配送员ID，用于校验承接片区"),
) -> dict[str, Any]:
    """按片区和交付期限查可接替配送单（其他片区不出现）。"""
    return find_meal_relief_candidates(area, deadline, rider_id)


@router.post("/meal-relief/{meal_id}/claim")
def api_claim_relief(
    meal_id: int,
    rider_id: int = Query(description="领取接替清单的配送员ID"),
) -> dict[str, Any]:
    """配送员领取某户接替清单（取餐资格）。"""
    return claim_meal_relief(meal_id, rider_id)


@router.post("/meal-relief/{meal_id}/cancel")
def api_cancel_relief(
    meal_id: int,
    operator: str = Query(default="社区管家", description="操作管家"),
) -> dict[str, Any]:
    """管家取消某户接替并释放原占用。"""
    return cancel_meal_relief(meal_id, operator)


@router.post("/meal-relief/relief/{relief_id}/release-occupancy")
def api_release_occupancy(
    relief_id: int,
    operator: str = Query(default="值班管家", description="值班人"),
) -> dict[str, Any]:
    """值班人解除清单对配送员的原占用。"""
    return release_relief_occupancy(relief_id, operator)


@router.post("/meal-deliver/{meal_id}/original-receipt")
def api_original_receipt(
    meal_id: int,
    receipt: str = Query(description="原司机送达回执"),
    delivered_at: str | None = Query(default=None, description="实际送达时间"),
) -> dict[str, Any]:
    """补录原司机送达回执；已领用未出发时自动释放接替占用。"""
    return record_meal_original_receipt(meal_id, receipt, delivered_at)


@router.post("/meal-relief/{meal_id}/relief-delivery")
def api_relief_delivery(
    meal_id: int,
    rider_id: int = Query(description="接替配送员ID"),
    receipt: str = Query(description="接替送达回执"),
    delivered_at: str | None = Query(default=None, description="实际送达时间"),
) -> dict[str, Any]:
    """接替配送员登记实际送达回执。"""
    return record_meal_relief_delivery(meal_id, rider_id, receipt, delivered_at)


@router.post("/meal-relief/reassign")
def api_reassign_rider(
    from_meal_id: int = Query(description="甲户配送单ID"),
    rider_id: int = Query(description="接替配送员ID"),
    to_meal_id: int = Query(description="乙户配送单ID"),
) -> dict[str, Any]:
    """接替工作台：尝试把同一配送员从甲户改排给乙户。"""
    return reassign_meal_relief_rider(from_meal_id, rider_id, to_meal_id)


@router.post("/meal-relief/reassign-open")
def api_reassign_open_rider(
    rider_id: int = Query(description="接替配送员ID"),
    to_meal_id: int = Query(description="目标配送单ID（乙户）"),
) -> dict[str, Any]:
    """接替工作台：自动定位配送员当前在途领取并改排到目标户。"""
    return reassign_open_meal_relief(rider_id, to_meal_id)


@router.get("/meal-relief/archive")
def api_relief_archive(
    period: str = Query(description="原配送时段"),
    area: str | None = Query(default=None, description="片区（可选）"),
) -> dict[str, Any]:
    """旧清单归档：凭原时段查原配送员及实际送达回执。"""
    return lookup_relief_archive(period, area)


@router.get("/care-plan/{care_plan_id}/meal-verification")
def api_care_plan_meal_verification(care_plan_id: int) -> dict[str, Any]:
    """照护计划依据关联接替清单的实际送达结果判断是否需要上门确认。"""
    return verify_care_plan_meal_delivery(care_plan_id)


@router.post("/care-plan/{care_plan_id}/home-verification")
def api_request_home_verification(
    care_plan_id: int,
    visitor: str = Query(description="上门核实人"),
    reason: str = Query(default="接替配送送达结果待核实", description="核实原因"),
) -> dict[str, Any]:
    """照护计划发起上门核实申请。"""
    return request_care_plan_home_verification(care_plan_id, visitor, reason)


# ============================================================================
# 链 4：健康档案 → 用药提醒
# ============================================================================

@router.post("/schedule-medicine")
def api_schedule_medicine(
    health_file_id: int,
    elder_id: int = Query(description="关联老人ID"),
) -> dict[str, Any]:
    """从健康档案生成用药提醒。"""
    return schedule_medicine_from_health(health_file_id, elder_id)


@router.post("/verify-medication-adherence")
def api_verify_medication(
    visit_id: int,
    medicine_rem_ids: str = Query(description="用药提醒ID列表(逗号分隔)"),
    result: str = Query(description="核实结果"),
) -> dict[str, Any]:
    """核实用药依从性。"""
    ids = [int(x.strip()) for x in medicine_rem_ids.split(",") if x.strip()]
    return verify_medication_adherence(visit_id, ids, result)


# ============================================================================
# 链 5：照护计划 → 康复训练 → 健康检查
# ============================================================================

@router.post("/schedule-rehab")
def api_schedule_rehab(
    care_plan_id: int,
    elder_id: int,
    train_items: str = Query(description="训练项目"),
    frequency: str = Query(description="训练频次"),
) -> dict[str, Any]:
    """从照护计划生成康复训练。"""
    return schedule_rehab_from_care(care_plan_id, elder_id, train_items, frequency)


@router.post("/evaluate-rehab-progress")
def api_evaluate_rehab(rehab_id: int, progress: str = Query(description="进展评估")) -> dict[str, Any]:
    """评估康复训练进展。"""
    return evaluate_rehab_progress(rehab_id, progress)


# ============================================================================
# 链 6：健康档案 → 定期体检
# ============================================================================

@router.post("/schedule-health-check")
def api_schedule_health_check(
    health_file_id: int,
    elder_id: int,
    check_date: str = Query(description="体检日期"),
    agency: str = Query(description="体检机构"),
) -> dict[str, Any]:
    """基于健康档案安排体检。"""
    return schedule_health_check_from_file(health_file_id, elder_id, check_date, agency)


@router.post("/update-health-from-check")
def api_update_health_from_check(check_id: int) -> dict[str, Any]:
    """体检结果回写健康档案。"""
    return update_health_from_check(check_id)


# ============================================================================
# 链 7：紧急救助 → 家属通知 → 健康档案
# ============================================================================

@router.post("/emergency-rescue")
def api_emergency_rescue(
    elder_id: int,
    rescue_time: str = Query(description="求助时间"),
    rescue_method: str = Query(description="求助方式"),
    response_minutes: int = Query(description="响应时长(分钟)"),
    result: str = Query(description="处置结果"),
) -> dict[str, Any]:
    """紧急救助（含家属通知和健康档案更新）。"""
    return emergency_rescue_with_notify(elder_id, rescue_time, rescue_method, response_minutes, result)


# ============================================================================
# 链 8：照护计划 → 居家清洁 → 服务评价
# ============================================================================

@router.post("/schedule-cleaning")
def api_schedule_cleaning(
    care_plan_id: int,
    clean_items: str = Query(description="清洁项目"),
    duration: str = Query(description="服务时长"),
    supplies: str = Query(default="", description="清洁用品"),
) -> dict[str, Any]:
    """安排居家清洁。"""
    return schedule_cleaning_from_care(care_plan_id, clean_items, duration, supplies)


@router.post("/rate-meal")
def api_rate_meal(
    evaluator: str = Query(description="评价对象"),
    meal_id: int = Query(description="助餐配送ID"),
    score: int = Query(description="评分 1-5"),
    feedback: str = Query(default="", description="反馈建议"),
) -> dict[str, Any]:
    """评价助餐配送服务。"""
    return rate_meal_service(evaluator, meal_id, score, feedback)


@router.post("/rate-clean")
def api_rate_clean(
    evaluator: str = Query(description="评价对象"),
    clean_id: int = Query(description="清洁任务ID"),
    score: int = Query(description="评分 1-5"),
    feedback: str = Query(default="", description="反馈建议"),
) -> dict[str, Any]:
    """评价居家清洁服务。"""
    return rate_clean_service(evaluator, clean_id, score, feedback)


# ============================================================================
# 链 9：志愿者调配
# ============================================================================

@router.post("/assign-volunteer")
def api_assign_volunteer(
    volunteer_id: int,
    target_type: str = Query(description="目标类型: home_visit / activity_org"),
    target_id: int = Query(description="目标ID"),
    schedule: str = Query(default="2小时", description="排班时长"),
) -> dict[str, Any]:
    """分配志愿者到探访或活动。"""
    return assign_volunteer(volunteer_id, target_type, target_id, schedule)


# ============================================================================
# 链 10：辅具管理
# ============================================================================

@router.post("/assign-device")
def api_assign_device(
    device_id: int,
    elder_id: int,
    rental_days: int | None = Query(default=None, description="租借天数"),
) -> dict[str, Any]:
    """分配辅具给老人。"""
    return assign_device_to_elder(device_id, elder_id, rental_days)


@router.post("/return-device")
def api_return_device(device_id: int) -> dict[str, Any]:
    """归还辅具。"""
    return return_device(device_id)


# ============================================================================
# 链 11：心理关怀
# ============================================================================

@router.post("/record-mental-care")
def api_record_mental_care(
    elder_id: int,
    assessment_tool: str = Query(description="评估工具"),
    mood: str = Query(description="主要情绪"),
    intervention: str = Query(description="干预方式"),
) -> dict[str, Any]:
    """记录心理关怀并同步健康档案。"""
    return record_mental_care_with_health(elder_id, assessment_tool, mood, intervention)


# ============================================================================
# 链 12：机构对接 → 照护计划
# ============================================================================

@router.post("/agency-to-care-plan")
def api_agency_to_care_plan(agency_link_id: int) -> dict[str, Any]:
    """机构对接记录转为照护计划。"""
    return agency_referral_to_care_plan(agency_link_id)


# ============================================================================
# 链 13：经费使用 → 服务评价
# ============================================================================

@router.post("/record-fund")
def api_record_fund(
    project: str = Query(description="支出项目"),
    amount: float = Query(description="金额"),
    date: str = Query(description="支出日期"),
    related_service_type: str | None = Query(default=None, description="关联服务类型"),
    related_service_id: int | None = Query(default=None, description="关联服务ID"),
) -> dict[str, Any]:
    """登记支出并关联服务评价。"""
    return record_fund_with_eval(project, amount, date, related_service_type, related_service_id)


# ============================================================================
# 照护等级升级检测
# ============================================================================

@router.get("/care-level-escalation/{elder_id}")
def api_check_escalation(elder_id: int) -> dict[str, Any]:
    """综合评估是否需要升级照护等级。"""
    return check_care_level_escalation(elder_id)


# ============================================================================
# 角色看板
# ============================================================================

@router.get("/dashboard/community-manager")
def api_community_manager_dashboard() -> dict[str, Any]:
    """社区管家看板。"""
    return community_manager_dashboard()


@router.get("/dashboard/nurse")
def api_nurse_dashboard() -> dict[str, Any]:
    """护理员看板。"""
    return nurse_dashboard()


@router.get("/dashboard/health-manager")
def api_health_manager_dashboard() -> dict[str, Any]:
    """健康管理师看板。"""
    return health_manager_dashboard()