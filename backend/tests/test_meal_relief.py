"""助餐配送接替链路测试。

以同片区同时段的两户（甲=配送单11、乙=配送单12）为主线，覆盖：
按片区+交付期限筛选、承接片区校验、领取/取消/值班释放、
一户一份有效送达结果、原司机迟到回执自动释放、改排乙户、
旧清单归档查询、照护计划依据实际送达结果决定上门核实。
"""
from __future__ import annotations


class TestReliefCandidates:
    """可接替配送单筛选。"""

    def test_filter_by_area_and_deadline(self, client, seed_store):
        resp = client.get("/api/business/meal-relief/candidates", params={
            "area": "朝阳区", "deadline": "2025-11-26 12:30"})
        assert resp.status_code == 200
        data = resp.json()
        assert data["ok"] is True
        ids = {item["meal_id"] for item in data["items"]}
        assert {11, 12} <= ids
        for item in data["items"]:
            assert item["片区"] == "朝阳区"
            assert item["交付期限"] <= "2025-11-26 12:30"

    def test_other_areas_never_appear(self, client, seed_store):
        # 海淀区有未完成餐，但查朝阳区时绝不能出现
        resp = client.get("/api/business/meal-relief/candidates", params={"area": "朝阳区"})
        data = resp.json()
        assert all(item["片区"] == "朝阳区" for item in data["items"])
        assert all(item["meal_id"] != 3 for item in data["items"])

    def test_deadline_excludes_later_meals(self, client, seed_store):
        resp = client.get("/api/business/meal-relief/candidates", params={
            "area": "朝阳区", "deadline": "2025-11-20 00:00"})
        data = resp.json()
        # 甲/乙交付期限为 11-26，晚于条件，不出现
        assert {11, 12}.isdisjoint({item["meal_id"] for item in data["items"]})

    def test_rider_without_area_cannot_see_claimable(self, client, seed_store):
        # 配送员2只承接海淀区，查朝阳区被拒
        resp = client.get("/api/business/meal-relief/candidates", params={
            "area": "朝阳区", "rider_id": 2})
        data = resp.json()
        assert data["ok"] is False
        assert "不承接" in data["message"]

    def test_area_required(self, client, seed_store):
        resp = client.get("/api/business/meal-relief/candidates", params={"area": ""})
        assert resp.json()["ok"] is False


class TestClaimRules:
    """领取接替清单规则。"""

    def test_claim_success_for_area_rider(self, client, seed_store):
        resp = client.post("/api/business/meal-relief/11/claim", params={"rider_id": 1})
        data = resp.json()
        assert data["ok"] is True
        assert data["entry"]["接替状态"] == "已领取待出发"
        assert data["entry"]["接替配送员"] == "何俊"

    def test_rider_from_other_area_cannot_claim(self, client, seed_store):
        resp = client.post("/api/business/meal-relief/11/claim", params={"rider_id": 2})
        data = resp.json()
        assert data["ok"] is False
        assert "不承接" in data["message"]

    def test_one_rider_one_open_claim_blocks_second_household(self, client, seed_store):
        first = client.post("/api/business/meal-relief/11/claim", params={"rider_id": 1})
        assert first.json()["ok"] is True
        # 已领甲且未出发，乙户的第二次领取被拦截
        second = client.post("/api/business/meal-relief/12/claim", params={"rider_id": 1})
        body = second.json()
        assert body["ok"] is False
        assert body["blocking_meal_id"] == 11
        assert "cancel-relief" in "".join(body["释放入口"])

    def test_occupied_meal_listed_in_occupied_not_claimable(self, client, seed_store):
        client.post("/api/business/meal-relief/11/claim", params={"rider_id": 1})
        resp = client.get("/api/business/meal-relief/candidates", params={"area": "朝阳区"})
        data = resp.json()
        occupied_ids = {item["meal_id"] for item in data["occupied"]}
        claimable_ids = {item["meal_id"] for item in data["items"]}
        assert 11 in occupied_ids
        assert 11 not in claimable_ids
        # 甲被占用不影响乙继续在可接替结果中
        assert 12 in claimable_ids

    def test_double_claim_same_rider_is_idempotent(self, client, seed_store):
        client.post("/api/business/meal-relief/11/claim", params={"rider_id": 1})
        again = client.post("/api/business/meal-relief/11/claim", params={"rider_id": 1})
        assert again.json()["ok"] is True

    def test_other_rider_cannot_claim_occupied_meal(self, client, seed_store):
        client.post("/api/business/meal-relief/11/claim", params={"rider_id": 1})
        blocked = client.post("/api/business/meal-relief/11/claim", params={"rider_id": 3})
        body = blocked.json()
        assert body["ok"] is False
        assert body["占用配送员"] == "何俊"
        assert body["释放入口"]


class TestCancelAndDutyRelease:
    """取消接替与值班人解除占用（原占用释放入口）。"""

    def test_manager_cancel_releases_rider_for_other_household(self, client, seed_store):
        client.post("/api/business/meal-relief/11/claim", params={"rider_id": 1})
        cancel = client.post("/api/business/meal-relief/11/cancel", params={"operator": "李管家"})
        assert cancel.json()["ok"] is True
        # 释放后可立即转领乙户
        claim_b = client.post("/api/business/meal-relief/12/claim", params={"rider_id": 1})
        assert claim_b.json()["ok"] is True
        assert claim_b.json()["entry"]["关联配送单ID"] == 12

    def test_cancel_does_not_remove_other_household(self, client, seed_store):
        client.post("/api/business/meal-relief/11/claim", params={"rider_id": 1})
        client.post("/api/business/meal-relief/11/cancel")
        resp = client.get("/api/business/meal-relief/candidates", params={"area": "朝阳区"})
        ids = {item["meal_id"] for item in resp.json()["items"]}
        assert 12 in ids  # 甲取消不影响乙
        # 甲取消后仍可重新生成接替清单
        assert 11 in ids

    def test_duty_release_occupancy_entry(self, client, seed_store):
        claimed = client.post("/api/business/meal-relief/11/claim", params={"rider_id": 1}).json()
        relief_id = claimed["relief_id"]
        release = client.post(
            f"/api/business/meal-relief/relief/{relief_id}/release-occupancy")
        assert release.json()["ok"] is True
        claim_b = client.post("/api/business/meal-relief/12/claim", params={"rider_id": 1})
        assert claim_b.json()["ok"] is True

    def test_cancel_delivered_relief_rejected(self, client, seed_store):
        client.post("/api/business/meal-relief/12/claim", params={"rider_id": 1})
        client.post("/api/business/meal-relief/12/relief-delivery", params={
            "rider_id": 1, "receipt": "本人签收"})
        resp = client.post("/api/business/meal-relief/12/cancel")
        assert resp.json()["ok"] is False


class TestSingleEffectiveDelivery:
    """一户只保留一份有效送达结果。"""

    def test_original_receipt_auto_releases_claimed_rider(self, client, seed_store):
        client.post("/api/business/meal-relief/11/claim", params={"rider_id": 1})
        resp = client.post("/api/business/meal-deliver/11/original-receipt", params={
            "receipt": "王师傅代签，已交本人", "delivered_at": "2025-11-26 12:10"})
        data = resp.json()
        assert data["ok"] is True
        assert data["released_rider"] == "何俊"
        meal = client.get("/api/meal_deliver/11").json()
        assert meal["有效送达结果"].startswith("原配送送达")
        # 占用已释放，配送员可以领乙
        claim_b = client.post("/api/business/meal-relief/12/claim", params={"rider_id": 1})
        assert claim_b.json()["ok"] is True

    def test_second_original_receipt_rejected(self, client, seed_store):
        client.post("/api/business/meal-deliver/11/original-receipt", params={"receipt": "已签收"})
        again = client.post("/api/business/meal-deliver/11/original-receipt", params={"receipt": "二次回执"})
        assert again.json()["ok"] is False

    def test_relief_delivery_writes_single_effective_result(self, client, seed_store):
        client.post("/api/business/meal-relief/12/claim", params={"rider_id": 3})
        resp = client.post("/api/business/meal-relief/12/relief-delivery", params={
            "rider_id": 3, "receipt": "家属代收"})
        assert resp.json()["ok"] is True
        meal = client.get("/api/meal_deliver/12").json()
        assert meal["有效送达结果"] == "接替配送送达：家属代收"
        # 已有接替送达，原司机迟到回执不能覆盖
        blocked = client.post("/api/business/meal-deliver/12/original-receipt", params={"receipt": "原司机补签"})
        assert blocked.json()["ok"] is False

    def test_relief_delivery_requires_claiming_rider(self, client, seed_store):
        client.post("/api/business/meal-relief/12/claim", params={"rider_id": 1})
        # 配送员3未领用该单
        resp = client.post("/api/business/meal-relief/12/relief-delivery", params={
            "rider_id": 3, "receipt": "代签"})
        assert resp.json()["ok"] is False

    def test_relief_delivery_without_claim_rejected(self, client, seed_store):
        resp = client.post("/api/business/meal-relief/12/relief-delivery", params={
            "rider_id": 1, "receipt": "代签"})
        assert resp.json()["ok"] is False


class TestReassignWorkbench:
    """甲已领未出发、原送达补到后把同一配送员排给乙。"""

    def test_reassign_blocked_while_occupancy_open_and_shows_entries(self, client, seed_store):
        client.post("/api/business/meal-relief/11/claim", params={"rider_id": 1})
        resp = client.post("/api/business/meal-relief/reassign", params={
            "from_meal_id": 11, "rider_id": 1, "to_meal_id": 12})
        data = resp.json()
        assert data["ok"] is False
        entries = "".join(data["释放入口"])
        assert "cancel" in entries
        assert "release-occupancy" in entries
        assert "original-receipt" in entries

    def test_reassign_succeeds_after_original_receipt_releases(self, client, seed_store):
        client.post("/api/business/meal-relief/11/claim", params={"rider_id": 1})
        client.post("/api/business/meal-deliver/11/original-receipt", params={
            "receipt": "王师傅迟到回执，已签收"})
        resp = client.post("/api/business/meal-relief/reassign", params={
            "from_meal_id": 11, "rider_id": 1, "to_meal_id": 12})
        data = resp.json()
        assert data["ok"] is True
        assert data["entry"]["关联配送单ID"] == 12
        assert data["entry"]["接替配送员"] == "何俊"

    def test_reassign_succeeds_after_manager_cancel(self, client, seed_store):
        client.post("/api/business/meal-relief/11/claim", params={"rider_id": 1})
        client.post("/api/business/meal-relief/11/cancel")
        resp = client.post("/api/business/meal-relief/reassign", params={
            "from_meal_id": 11, "rider_id": 1, "to_meal_id": 12})
        assert resp.json()["ok"] is True

    def test_reassign_open_auto_locates_jia_household(self, client, seed_store):
        # 工作台只给配送员+乙户ID，后端自动定位其在途领取的甲户
        client.post("/api/business/meal-relief/11/claim", params={"rider_id": 1})
        blocked = client.post("/api/business/meal-relief/reassign-open", params={
            "rider_id": 1, "to_meal_id": 12})
        body = blocked.json()
        assert body["ok"] is False
        assert body["blocking_relief_id"]
        # 甲户原回执补到自动释放后，同一入口直接改排乙户
        client.post("/api/business/meal-deliver/11/original-receipt", params={"receipt": "已签收"})
        ok = client.post("/api/business/meal-relief/reassign-open", params={
            "rider_id": 1, "to_meal_id": 12})
        data = ok.json()
        assert data["ok"] is True
        assert data["entry"]["关联配送单ID"] == 12


class TestArchiveLookup:
    """旧清单凭原时段可追溯原配送员与实际送达回执。"""

    def test_archive_keeps_cancelled_and_delivered_lists(self, client, seed_store):
        # 甲：领取后取消；乙：领取后接替送达
        client.post("/api/business/meal-relief/11/claim", params={"rider_id": 1})
        client.post("/api/business/meal-relief/11/cancel")
        client.post("/api/business/meal-relief/12/claim", params={"rider_id": 1})
        client.post("/api/business/meal-relief/12/relief-delivery", params={
            "rider_id": 1, "receipt": "本人签收"})

        resp = client.get("/api/business/meal-relief/archive", params={
            "period": "2025-11-26 午餐", "area": "朝阳区"})
        data = resp.json()
        assert data["ok"] is True
        by_meal = {item["meal_id"]: item for item in data["items"]}
        assert set(by_meal) == {11, 12}
        assert by_meal[11]["原配送员"] == "王师傅"
        assert by_meal[11]["接替状态"] == "已取消"
        assert by_meal[12]["有效送达结果"] == "接替配送送达：本人签收"

    def test_archive_requires_period(self, client, seed_store):
        resp = client.get("/api/business/meal-relief/archive", params={"period": ""})
        assert resp.json()["ok"] is False


class TestCarePlanVerification:
    """照护计划依据关联清单实际送达结果决定是否上门确认。"""

    def test_needs_verification_when_no_effective_delivery(self, client, seed_store):
        resp = client.get("/api/business/care-plan/10/meal-verification")
        data = resp.json()
        assert data["ok"] is True
        assert data["needs_home_verification"] is True
        assert data["未送达户数"] >= 1

    def test_no_verification_after_effective_delivery(self, client, seed_store):
        client.post("/api/business/meal-relief/12/claim", params={"rider_id": 3})
        client.post("/api/business/meal-relief/12/relief-delivery", params={
            "rider_id": 3, "receipt": "本人签收"})
        resp = client.get("/api/business/care-plan/10/meal-verification")
        data = resp.json()
        assert data["needs_home_verification"] is False

    def test_request_home_verification_creates_visit(self, client, seed_store):
        resp = client.post("/api/business/care-plan/10/home-verification", params={
            "visitor": "护理员-张", "reason": "乙户接替结果待核实"})
        data = resp.json()
        assert data["ok"] is True
        assert data["visit_id"] > 0
        visit = client.get(f"/api/home_visit/{data['visit_id']}").json()
        assert visit["关联照护计划ID"] == 10
        assert "接替" in visit["备注说明"]

    def test_home_verification_skipped_when_all_delivered(self, client, seed_store):
        client.post("/api/business/meal-relief/12/claim", params={"rider_id": 3})
        client.post("/api/business/meal-relief/12/relief-delivery", params={
            "rider_id": 3, "receipt": "本人签收"})
        resp = client.post("/api/business/care-plan/10/home-verification", params={"visitor": "护理员-张"})
        data = resp.json()
        assert data["ok"] is True
        assert data["visit_id"] is None


class TestEndToEndScenario:
    """题目主线：甲回执迟到、乙等待另一次领取的完整工作台流程。"""

    def test_full_jia_yi_workflow(self, client, seed_store):
        # 1. 管家按片区+期限查到甲乙两户可接替
        listing = client.get("/api/business/meal-relief/candidates", params={
            "area": "朝阳区", "deadline": "2025-11-26 12:30", "rider_id": 1}).json()
        assert {item["meal_id"] for item in listing["items"]} >= {11, 12}

        # 2. 配送员何俊领用甲户，尚未出发
        assert client.post("/api/business/meal-relief/11/claim",
                           params={"rider_id": 1}).json()["ok"] is True
        # 3. 此时领乙被拦，给出释放入口
        blocked = client.post("/api/business/meal-relief/12/claim",
                              params={"rider_id": 1}).json()
        assert blocked["ok"] is False

        # 4. 甲户原司机迟到回执补到，自动释放何俊的占用
        receipt = client.post("/api/business/meal-deliver/11/original-receipt", params={
            "receipt": "王师傅回执迟到，餐已交本人"}).json()
        assert receipt["released_rider"] == "何俊"

        # 5. 照护计划9（甲户）此时已有关联清单的实际送达结果，不再需要上门
        plan_jia = client.get("/api/business/care-plan/9/meal-verification").json()
        assert plan_jia["needs_home_verification"] is False

        # 6. 工作台把何俊改排给乙户
        reassigned = client.post("/api/business/meal-relief/reassign", params={
            "from_meal_id": 11, "rider_id": 1, "to_meal_id": 12}).json()
        assert reassigned["ok"] is True
        assert reassigned["entry"]["关联配送单ID"] == 12

        # 7. 同时照护计划10（乙户）因仍无有效送达结果，申请上门核实
        visit = client.post("/api/business/care-plan/10/home-verification", params={
            "visitor": "护理员-张"}).json()
        assert visit["visit_id"] > 0

        # 8. 何俊送达乙户并回执
        delivery = client.post("/api/business/meal-relief/12/relief-delivery", params={
            "rider_id": 1, "receipt": "乙户本人签收"}).json()
        assert delivery["ok"] is True

        # 9. 两户各只有一份有效送达结果，且互相独立
        meal_jia = client.get("/api/meal_deliver/11").json()
        meal_yi = client.get("/api/meal_deliver/12").json()
        assert meal_jia["有效送达结果"].startswith("原配送送达")
        assert meal_yi["有效送达结果"] == "接替配送送达：乙户本人签收"

        # 10. 旧清单凭原时段仍可查到原配送员与实际回执
        archive = client.get("/api/business/meal-relief/archive",
                             params={"period": "2025-11-26 午餐"}).json()
        assert len(archive["items"]) == 2
        assert all(item["原配送员"] == "王师傅" for item in archive["items"])
