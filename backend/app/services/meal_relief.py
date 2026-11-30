"""助餐配送接替领域服务。

承载「可接替配送 → 领取/释放 → 送达回执 → 照护计划核实」整条链路的业务规则，
所有状态流转只在本服务内修改，路由层和 ``app.business`` 只做薄封装。

核心约束：
- 只有愿意承接该片区的在岗配送员能领取清单，其他片区不出现在可接替结果；
- 一户只保留一份有效送达结果（原司机回执或接替送达回执，先到为准）；
- 一户的接替失败（取消/释放）不影响同批其他户，清单按户独立；
- 旧清单（含已取消）长期保留，可凭原配送时段查到原配送员与实际送达回执；
- 照护计划依据关联清单上的实际送达结果决定是否还要上门确认。
"""
from __future__ import annotations

from datetime import datetime
from typing import Any

from app.store import store

# 清单开放状态：仍可能被领取或被释放
OPEN_STATUSES = ("待接替", "已领取待出发")
# 已终结状态：清单不再出现在可接替结果
CLOSED_STATUSES = ("接替送达", "原单已送达", "已取消")


def _now() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _next_id(module: str) -> int:
    return max((int(row.get("id", 0)) for row in store.rows(module)), default=0) + 1


def _history(action: str, operator: str, note: str) -> dict[str, str]:
    return {"时间": _now(), "动作": action, "操作人": operator, "说明": note}


def _rider_areas(rider: dict[str, Any]) -> list[str]:
    raw = str(rider.get("承接片区", ""))
    for sep in ("、", "，", ",", "/"):
        raw = raw.replace(sep, "|")
    return [part.strip() for part in raw.split("|") if part.strip()]


def _find_rider(rider_id: int) -> dict[str, Any] | None:
    return store.find("delivery_rider", rider_id)


def _rider_covers_area(rider: dict[str, Any], area: str) -> bool:
    return area.strip() in _rider_areas(rider)


def _rider_open_claim(rider: dict[str, Any]) -> dict[str, Any] | None:
    """配送员当前唯一的在途领取（同一时间只允许领用一份未出发的接替餐）。"""
    name = rider.get("配送员姓名", "")
    for relief in store.rows("delivery_relief"):
        if relief.get("接替状态") == "已领取待出发" and relief.get("接替配送员") == name:
            return relief
    return None


def _validate_rider(rider_id: int, area: str | None = None) -> tuple[dict[str, Any] | None, str]:
    rider = _find_rider(rider_id)
    if rider is None:
        return None, f"配送员 {rider_id} 不存在"
    if rider.get("在岗状态") != "在岗":
        return None, f"配送员「{rider.get('配送员姓名', '')}」当前不在岗，不能领取接替清单"
    if area is not None and not _rider_covers_area(rider, area):
        return None, (
            f"配送员「{rider.get('配送员姓名', '')}」承接片区为"
            f"「{rider.get('承接片区', '')}」，不承接「{area}」，该片区清单不可领取"
        )
    return rider, ""


def _sync_meal_from_relief(meal: dict[str, Any], relief: dict[str, Any]) -> None:
    meal["接替状态"] = relief["接替状态"]
    meal["接替配送员"] = relief.get("接替配送员", "")
    meal["接替清单ID"] = relief["id"]


def _get_or_create_relief(meal: dict[str, Any]) -> tuple[dict[str, Any] | None, str]:
    """为配送单取开放中的清单；若只有已取消清单且仍未送达，则新开一份。"""
    existing = [
        r for r in store.rows("delivery_relief")
        if r.get("关联配送单ID") == meal["id"]
    ]
    open_one = next((r for r in existing if r.get("接替状态") in OPEN_STATUSES), None)
    if open_one is not None:
        return open_one, ""

    effective = str(meal.get("有效送达结果", "")).strip()
    if effective:
        return None, f"配送单 {meal['id']} 已存在有效送达结果「{effective}」，一户只保留一份有效结果"

    # 已取消清单保留为历史归档，同时允许重新发起接替
    rows = store.rows("delivery_relief")
    new_id = _next_id("delivery_relief")
    relief = {
        "id": new_id,
        "status": "待确认",
        "pending": True,
        "abnormal": False,
        "登记编号": f"RELF-{new_id:04d}",
        "负责人": "值班管家",
        "生效版本": "v1",
        "备注说明": f"由配送单 {meal['id']} 生成的接替清单",
        "片区": meal.get("片区", ""),
        "交付期限": meal.get("送达时间", ""),
        "原配送时段": meal.get("原配送时段", ""),
        "原配送员": meal.get("原配送员", ""),
        "接替状态": "待接替",
        "接替配送员": "",
        "接替配送员ID": None,
        "有效送达结果": "",
        "原送达回执": "",
        "原送达时间": "",
        "接替送达回执": "",
        "接替送达时间": "",
        "关联配送单ID": meal["id"],
        "关联老人ID": meal.get("关联老人ID"),
        "关联照护计划ID": meal.get("关联照护计划ID"),
        "操作历史": [_history("生成清单", "值班管家", f"片区「{meal.get('片区', '')}」交付期限 {meal.get('送达时间', '')}")],
    }
    rows.append(relief)
    meal["接替状态"] = "待接替"
    meal["接替清单ID"] = new_id
    return relief, ""


# ============================================================================
# 筛选可接替配送：按片区 + 交付期限
# ============================================================================

def find_relief_candidates(area: str, deadline: str | None = None,
                           rider_id: int | None = None) -> dict[str, Any]:
    """查可接替清单：只返回该片区、仍未送达且未被占用的配送单。

    其他片区一律不出现；已被其他配送员领用（已领取待出发）的单放入
    ``occupied`` 仅供工作台查看，不能重复领取。
    """
    area = (area or "").strip()
    if not area:
        return {"ok": False, "message": "必须指定片区才能查询可接替清单"}

    rider: dict[str, Any] | None = None
    if rider_id is not None:
        rider, err = _validate_rider(rider_id, area)
        if err:
            return {"ok": False, "message": err}

    meals = store.rows("meal_deliver")
    claimable: list[dict[str, Any]] = []
    occupied: list[dict[str, Any]] = []

    for meal in meals:
        if meal.get("status") in ("草稿", "已撤回"):
            continue  # 未生效或已撤回的配送单不进入接替流程
        if str(meal.get("片区", "")).strip() != area:
            continue  # 其他片区不出现在可接替结果
        if deadline and str(meal.get("送达时间", "")) > deadline:
            continue  # 交付期限晚于查询条件
        if str(meal.get("有效送达结果", "")).strip():
            continue  # 已有有效送达结果，无需接替

        existing = [
            r for r in store.rows("delivery_relief")
            if r.get("关联配送单ID") == meal["id"]
        ]
        open_claim = next((r for r in existing if r.get("接替状态") == "已领取待出发"), None)
        if open_claim is not None:
            occupied.append({
                "meal_id": meal["id"],
                "relief_id": open_claim["id"],
                "登记编号": meal.get("登记编号"),
                "片区": meal.get("片区"),
                "交付期限": meal.get("送达时间"),
                "原配送时段": meal.get("原配送时段"),
                "原配送员": meal.get("原配送员"),
                "接替状态": "已领取待出发",
                "占用配送员": open_claim.get("接替配送员"),
            })
            continue

        relief, err = _get_or_create_relief(meal)
        if relief is None:
            continue
        claimable.append({
            "meal_id": meal["id"],
            "relief_id": relief["id"],
            "登记编号": meal.get("登记编号"),
            "餐食类型": meal.get("餐食类型"),
            "配送地址": meal.get("配送地址"),
            "片区": meal.get("片区"),
            "交付期限": meal.get("送达时间"),
            "原配送时段": meal.get("原配送时段"),
            "原配送员": meal.get("原配送员"),
            "接替状态": relief.get("接替状态"),
            "关联老人ID": meal.get("关联老人ID"),
        })

    eligible_riders = [
        r.get("配送员姓名")
        for r in store.rows("delivery_rider")
        if r.get("在岗状态") == "在岗" and _rider_covers_area(r, area)
    ]

    return {
        "ok": True,
        "message": f"片区「{area}」可接替配送单 {len(claimable)} 份，占用中 {len(occupied)} 份",
        "area": area,
        "deadline": deadline or "",
        "items": claimable,
        "occupied": occupied,
        "可领取配送员": eligible_riders,
        "查询配送员": rider.get("配送员姓名") if rider else "",
    }


# ============================================================================
# 领取 / 释放
# ============================================================================

def claim_relief(meal_id: int, rider_id: int) -> dict[str, Any]:
    """配送员领用某户的取餐资格；同一配送员同一时间只能有一份在途领取。"""
    meal = store.find("meal_deliver", meal_id)
    if meal is None:
        return {"ok": False, "message": f"配送单 {meal_id} 不存在"}
    if meal.get("status") in ("草稿", "已撤回"):
        return {"ok": False, "message": f"配送单 {meal_id} 未生效或已撤回，不能领取接替"}
    if str(meal.get("有效送达结果", "")).strip():
        return {"ok": False, "message": f"配送单 {meal_id} 已有有效送达结果，不能再领取接替"}

    rider, err = _validate_rider(rider_id, str(meal.get("片区", "")))
    if err:
        return {"ok": False, "message": err}

    relief, err = _get_or_create_relief(meal)
    if relief is None:
        return {"ok": False, "message": err}

    if relief["接替状态"] == "已领取待出发":
        if relief.get("接替配送员ID") == rider_id:
            return {"ok": True, "message": "该清单已由当前配送员领用，无需重复领取", "relief_id": relief["id"]}
        return {
            "ok": False,
            "message": f"配送单 {meal_id} 已被「{relief.get('接替配送员')}」领用，需先解除原占用",
            "relief_id": relief["id"],
            "占用配送员": relief.get("接替配送员"),
            "释放入口": ["管家取消接替(cancel-relief)", "值班人解除占用(release-occupancy)"],
        }

    blocking = _rider_open_claim(rider)
    if blocking is not None:
        return {
            "ok": False,
            "message": (
                f"配送员「{rider['配送员姓名']}」已领用配送单 {blocking.get('关联配送单ID')} "
                "且尚未出发/释放，请先取消接替或由值班人解除原占用后再领取"
            ),
            "blocking_relief_id": blocking["id"],
            "blocking_meal_id": blocking.get("关联配送单ID"),
            "释放入口": ["管家取消接替(cancel-relief)", "值班人解除占用(release-occupancy)"],
        }

    relief["接替状态"] = "已领取待出发"
    relief["接替配送员"] = rider["配送员姓名"]
    relief["接替配送员ID"] = rider_id
    relief["操作历史"].append(_history("领取接替", rider["配送员姓名"], f"领用配送单 {meal_id} 的取餐资格，尚未出发"))
    _sync_meal_from_relief(meal, relief)
    return {
        "ok": True,
        "message": f"配送员「{rider['配送员姓名']}」已领取配送单 {meal_id} 的接替资格",
        "relief_id": relief["id"],
        "entry": relief,
    }


def _release(relief: dict[str, Any], meal: dict[str, Any], reason: str, operator: str) -> None:
    rider_name = relief.get("接替配送员", "")
    relief["接替状态"] = "已取消"
    relief["接替配送员"] = ""
    relief["接替配送员ID"] = None
    relief["pending"] = False
    relief["操作历史"].append(_history(reason, operator, f"解除原占用，释放配送员「{rider_name}」"))
    meal["接替状态"] = "接替已取消"
    meal["接替配送员"] = ""
    # 接替清单ID保留，旧清单仍可凭原时段归档查询


def cancel_relief(meal_id: int, operator: str = "社区管家") -> dict[str, Any]:
    """管家取消某户的接替：仅开放中的清单可取消，已送达的不能取消。"""
    meal = store.find("meal_deliver", meal_id)
    if meal is None:
        return {"ok": False, "message": f"配送单 {meal_id} 不存在"}
    relief = next((
        r for r in store.rows("delivery_relief")
        if r.get("关联配送单ID") == meal_id and r.get("接替状态") in OPEN_STATUSES
    ), None)
    if relief is None:
        return {"ok": False, "message": f"配送单 {meal_id} 没有可取消的开放接替清单"}
    if str(meal.get("有效送达结果", "")).strip():
        return {"ok": False, "message": "已有有效送达结果，不能取消接替"}

    claimed = relief["接替状态"] == "已领取待出发"
    _release(relief, meal, "管家取消接替", operator)
    return {
        "ok": True,
        "message": (
            f"已取消配送单 {meal_id} 的接替"
            + ("，原占用配送员已释放，可转领其他清单" if claimed else "")
        ),
        "relief_id": relief["id"],
    }


def release_occupancy(relief_id: int, operator: str = "值班管家") -> dict[str, Any]:
    """值班人入口：直接解除某份清单对配送员的占用。"""
    relief = store.find("delivery_relief", relief_id)
    if relief is None:
        return {"ok": False, "message": f"接替清单 {relief_id} 不存在"}
    if relief.get("接替状态") not in OPEN_STATUSES:
        return {"ok": False, "message": f"清单 {relief_id} 状态为「{relief.get('接替状态')}」，无占用可解除"}
    meal = store.find("meal_deliver", relief["关联配送单ID"])
    if meal is None:
        return {"ok": False, "message": "清单关联的配送单不存在"}
    if str(meal.get("有效送达结果", "")).strip():
        return {"ok": False, "message": "已有有效送达结果，不能解除占用"}

    _release(relief, meal, "值班人解除占用", operator)
    return {
        "ok": True,
        "message": f"值班人已解除清单 {relief_id} 的原占用，配送员可继续后续领取",
        "relief_id": relief_id,
    }


# ============================================================================
# 送达回执：一户只保留一份有效送达结果
# ============================================================================

def record_original_receipt(meal_id: int, receipt: str,
                            delivered_at: str | None = None) -> dict[str, Any]:
    """补录原司机送达回执；若接替人已领用未出发，自动释放其占用。"""
    meal = store.find("meal_deliver", meal_id)
    if meal is None:
        return {"ok": False, "message": f"配送单 {meal_id} 不存在"}
    receipt = (receipt or "").strip()
    if not receipt:
        return {"ok": False, "message": "送达回执内容不能为空"}
    if str(meal.get("有效送达结果", "")).strip():
        return {
            "ok": False,
            "message": f"配送单 {meal_id} 已有有效送达结果「{meal['有效送达结果']}」，一户只保留一份有效结果",
        }

    delivered_at = delivered_at or _now()
    meal["原送达回执"] = receipt
    meal["原送达时间"] = delivered_at
    meal["有效送达结果"] = f"原配送送达：{receipt}"

    open_relief = next((
        r for r in store.rows("delivery_relief")
        if r.get("关联配送单ID") == meal_id and r.get("接替状态") in OPEN_STATUSES
    ), None)
    released_rider = ""
    if open_relief is not None:
        released_rider = str(open_relief.get("接替配送员", ""))
        open_relief["原送达回执"] = receipt
        open_relief["原送达时间"] = delivered_at
        open_relief["有效送达结果"] = meal["有效送达结果"]
        open_relief["接替状态"] = "原单已送达"
        open_relief["接替配送员"] = ""
        open_relief["接替配送员ID"] = None
        open_relief["pending"] = False
        note = "原司机送达回执迟到，按原单送达收口"
        if released_rider:
            note += f"，自动释放配送员「{released_rider}」的占用"
        open_relief["操作历史"].append(_history("原单回执到达", "原配送员", note))
        meal["接替状态"] = "无需接替"
        meal["接替配送员"] = ""

    return {
        "ok": True,
        "message": f"配送单 {meal_id} 已记录原司机送达回执"
                   + (f"，配送员「{released_rider}」已释放可转领" if released_rider else ""),
        "released_rider": released_rider,
    }


def record_relief_delivery(meal_id: int, rider_id: int, receipt: str,
                           delivered_at: str | None = None) -> dict[str, Any]:
    """接替配送员送达后回执；只有领用本人且在途状态才能登记。"""
    meal = store.find("meal_deliver", meal_id)
    if meal is None:
        return {"ok": False, "message": f"配送单 {meal_id} 不存在"}
    if str(meal.get("有效送达结果", "")).strip():
        return {"ok": False, "message": f"配送单 {meal_id} 已有有效送达结果，不能重复登记"}

    rider, err = _validate_rider(rider_id)
    if err:
        return {"ok": False, "message": err}

    relief = next((
        r for r in store.rows("delivery_relief")
        if r.get("关联配送单ID") == meal_id and r.get("接替状态") in OPEN_STATUSES
    ), None)
    if relief is None:
        return {"ok": False, "message": f"配送单 {meal_id} 没有进行中的接替清单"}
    if relief.get("接替状态") != "已领取待出发":
        return {"ok": False, "message": "清单尚未被领取，不能登记接替送达"}
    if relief.get("接替配送员ID") != rider_id:
        return {"ok": False, "message": f"只有领用配送员「{relief.get('接替配送员')}」能登记该户送达"}

    receipt = (receipt or "").strip()
    if not receipt:
        return {"ok": False, "message": "送达回执内容不能为空"}
    delivered_at = delivered_at or _now()
    effective = f"接替配送送达：{receipt}"
    relief["接替送达回执"] = receipt
    relief["接替送达时间"] = delivered_at
    relief["有效送达结果"] = effective
    relief["接替状态"] = "接替送达"
    relief["pending"] = False
    relief["操作历史"].append(_history("接替送达", rider["配送员姓名"], f"接替送达回执：{receipt}"))

    meal["有效送达结果"] = effective
    meal["接替状态"] = "接替送达"
    meal["pending"] = False
    return {"ok": True, "message": f"配送单 {meal_id} 接替送达已登记", "relief_id": relief["id"], "entry": relief}


# ============================================================================
# 接替工作台：把同一配送员从甲户改排给乙户
# ============================================================================

def reassign_rider_to_meal(from_meal_id: int, rider_id: int, to_meal_id: int) -> dict[str, Any]:
    """尝试把配送员从甲户转排给乙户；甲户占用未释放时明确给出释放入口。"""
    rider = _find_rider(rider_id)
    if rider is None:
        return {"ok": False, "message": f"配送员 {rider_id} 不存在"}
    target_meal = store.find("meal_deliver", to_meal_id)
    if target_meal is None:
        return {"ok": False, "message": f"目标配送单 {to_meal_id} 不存在"}

    claim = _rider_open_claim(rider)
    if claim is not None and claim.get("关联配送单ID") != from_meal_id:
        return {
            "ok": False,
            "message": f"配送员当前占用的是配送单 {claim.get('关联配送单ID')}，与指定甲户 {from_meal_id} 不一致",
        }
    if claim is not None:
        return {
            "ok": False,
            "message": (
                f"甲户 {from_meal_id} 仍处「已领取待出发」，需先释放原占用才能改排乙户："
                "管家执行取消接替，或值班人执行解除占用；若甲户原司机回执补到，登记原送达回执会自动释放"
            ),
            "blocking_relief_id": claim["id"],
            "释放入口": [
                f"POST /api/business/meal-relief/{from_meal_id}/cancel",
                f"POST /api/business/meal-relief/relief/{claim['id']}/release-occupancy",
                f"POST /api/business/meal-deliver/{from_meal_id}/original-receipt",
            ],
        }

    # 占用已释放（或甲户原单已送达自动释放），直接领取乙户
    result = claim_relief(to_meal_id, rider_id)
    if result.get("ok"):
        result["message"] = f"甲户占用已释放，配送员「{rider['配送员姓名']}」已改排乙户 {to_meal_id}"
    return result


def reassign_open_claim_to_meal(rider_id: int, to_meal_id: int) -> dict[str, Any]:
    """工作台入口：把配送员当前在途领取（甲户）改排到指定乙户。

    若甲户仍占用则返回释放入口；甲户原单回执补到自动释放后可直接改排。
    """
    rider = _find_rider(rider_id)
    if rider is None:
        return {"ok": False, "message": f"配送员 {rider_id} 不存在"}
    target_meal = store.find("meal_deliver", to_meal_id)
    if target_meal is None:
        return {"ok": False, "message": f"目标配送单 {to_meal_id} 不存在"}

    claim = _rider_open_claim(rider)
    if claim is None:
        # 没有在途占用，直接领取目标户
        result = claim_relief(to_meal_id, rider_id)
        if result.get("ok"):
            result["message"] = f"配送员「{rider['配送员姓名']}」无在途占用，已直接领取配送单 {to_meal_id}"
        return result

    return reassign_rider_to_meal(
        int(claim.get("关联配送单ID")), rider_id, to_meal_id,
    )


# ============================================================================
# 旧清单归档查询：凭原配送时段查原配送员与实际送达回执
# ============================================================================

def archive_lookup(period: str, area: str | None = None) -> dict[str, Any]:
    period = (period or "").strip()
    if not period:
        return {"ok": False, "message": "必须提供原配送时段才能查询旧清单"}
    rows = [
        r for r in store.rows("delivery_relief")
        if str(r.get("原配送时段", "")).strip() == period
        and (not area or str(r.get("片区", "")).strip() == area.strip())
    ]
    items = [
        {
            "relief_id": r.get("id"),
            "meal_id": r.get("关联配送单ID"),
            "片区": r.get("片区"),
            "原配送时段": r.get("原配送时段"),
            "原配送员": r.get("原配送员"),
            "接替状态": r.get("接替状态"),
            "接替配送员": r.get("接替配送员"),
            "原送达回执": r.get("原送达回执"),
            "原送达时间": r.get("原送达时间"),
            "接替送达回执": r.get("接替送达回执"),
            "接替送达时间": r.get("接替送达时间"),
            "有效送达结果": r.get("有效送达结果"),
            "操作历史": r.get("操作历史"),
        }
        for r in rows
    ]
    return {
        "ok": True,
        "message": f"原配送时段「{period}」共查到接替清单 {len(items)} 份（含已取消/已送达）",
        "items": items,
    }


# ============================================================================
# 照护计划：依据关联接替清单的实际送达结果决定是否上门核实
# ============================================================================

def _plan_meals(care_plan_id: int) -> list[dict[str, Any]]:
    plan = store.find("care_plan", care_plan_id)
    if plan is None:
        return []
    elder_id = plan.get("关联老人ID")
    return [
        m for m in store.rows("meal_deliver")
        if m.get("status") != "草稿"  # 草稿餐单尚未形成配送义务，不参与上门核实判断
        and (
            m.get("关联照护计划ID") == care_plan_id
            or (elder_id is not None and m.get("关联老人ID") == elder_id)
        )
    ]


def care_plan_verification(care_plan_id: int) -> dict[str, Any]:
    plan = store.find("care_plan", care_plan_id)
    if plan is None:
        return {"ok": False, "message": f"照护计划 {care_plan_id} 不存在"}
    meals = _plan_meals(care_plan_id)
    if not meals:
        return {"ok": False, "message": f"照护计划 {care_plan_id} 没有关联的助餐配送单"}

    households = []
    missing = 0
    for meal in meals:
        effective = str(meal.get("有效送达结果", "")).strip()
        if not effective:
            missing += 1
        households.append({
            "meal_id": meal["id"],
            "登记编号": meal.get("登记编号"),
            "片区": meal.get("片区"),
            "接替状态": meal.get("接替状态"),
            "有效送达结果": effective or "未取得有效送达结果",
            "需要上门确认": not bool(effective),
        })

    needs_visit = missing > 0
    return {
        "ok": True,
        "care_plan_id": care_plan_id,
        "needs_home_verification": needs_visit,
        "未送达户数": missing,
        "message": (
            f"照护计划 {care_plan_id} 有 {missing} 户缺少有效送达结果，需要上门核实"
            if needs_visit else
            f"照护计划 {care_plan_id} 关联户均已有有效送达结果，无需上门确认"
        ),
        "households": households,
    }


def request_home_verification(care_plan_id: int, visitor: str,
                              reason: str = "接替配送送达结果待核实") -> dict[str, Any]:
    """照护计划发起上门核实申请；全部已送达则不生成探访任务。"""
    decision = care_plan_verification(care_plan_id)
    if not decision.get("ok"):
        return decision
    if not decision["needs_home_verification"]:
        return {"ok": True, "message": "关联接替清单均已有实际送达结果，无需上门确认", "visit_id": None}

    rows = store.rows("home_visit")
    new_id = _next_id("home_visit")
    visit = {
        "id": new_id,
        "status": "草稿",
        "pending": True,
        "abnormal": False,
        "探访日期": _now()[:10],
        "精神状态": "",
        "生活自理": "",
        "异常体征": "",
        "登记编号": f"HOME-{new_id:04d}",
        "负责人": visitor,
        "生效版本": "v1",
        "备注说明": f"照护计划 {care_plan_id} 上门核实：{reason}",
        "关联照护计划ID": care_plan_id,
        "核实来源": "助餐接替清单送达结果",
    }
    rows.append(visit)
    return {
        "ok": True,
        "message": f"已为照护计划 {care_plan_id} 申请上门核实（探访单 {new_id}）",
        "visit_id": new_id,
        "未送达户数": decision["未送达户数"],
        "entry": visit,
    }
