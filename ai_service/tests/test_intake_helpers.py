from types import SimpleNamespace

from ai_service.intake import (
    FEATURE,
    ExtractedValue,
    NormalizationChange,
    _ambiguous_numeric_date_spans,
    _build_handoff_summary,
    _date_order_conflicts,
    _is_safe_clarification_question,
    _extract_contact_evidence,
    _validated_clarification_questions,
    _validated_normalization,
    _valid_service_value,
    fake_handler,
    required_missing,
)


def test_unknown_service_requires_a_customer_clarification():
    assert required_missing("UNKNOWN", {}) == ["service_type"]


def test_contact_extraction_keeps_source_evidence():
    text = "Tôi là Nguyễn Minh An, gọi 0908 777 666 hoặc an@example.com"
    found = _extract_contact_evidence(text)
    assert found["phone"]["source_text"] == "0908 777 666"
    assert found["email"]["value"] == "an@example.com"
    assert found["contact_name"]["value"] == "Nguyễn Minh An"


def test_normalization_only_applies_changes_matching_source():
    source = "Giao hang tai Ha Noi"
    changes = [
        NormalizationChange(before="Giao hang", after="Giao hàng", reason="Diacritics"),
        NormalizationChange(before="Hồ Chí Minh", after="HCM", reason="Not in source"),
    ]
    normalized, accepted = _validated_normalization(source, changes)
    assert normalized == "Giao hàng tai Ha Noi"
    assert len(accepted) == 1


def test_normalization_changes_are_matched_to_original_source_spans():
    source = "foo bar"
    changes = [
        NormalizationChange(before="foo", after="bar", reason="normalize"),
        NormalizationChange(before="bar", after="baz", reason="normalize"),
    ]
    normalized, accepted = _validated_normalization(source, changes)
    assert normalized == "bar baz"
    assert len(accepted) == 2


def test_ambiguous_source_span_is_preserved_while_other_changes_apply():
    source = "Ha Noi; 03/04/2027"
    changes = [
        NormalizationChange(before="Ha Noi", after="Hà Nội", reason="Diacritics"),
        NormalizationChange(before="03/04/2027", after="2027-04-03", reason="Date format"),
    ]
    normalized, accepted = _validated_normalization(source, changes, ["03/04/2027"])
    assert normalized == "Hà Nội; 03/04/2027"
    assert len(accepted) == 1


def test_ambiguous_numeric_dates_are_detected_without_blocking_clear_dates():
    source = "03/04/2027 va 13/04/2027"
    ambiguous = _ambiguous_numeric_date_spans(source)
    changes = [
        NormalizationChange(before="03/04/2027", after="2027-04-03", reason="Date"),
        NormalizationChange(before="13/04/2027", after="2027-04-13", reason="Date"),
    ]
    normalized, accepted = _validated_normalization(source, changes, ambiguous)
    assert ambiguous == ["03/04/2027"]
    assert normalized == "03/04/2027 va 2027-04-13"
    assert len(accepted) == 1


def test_date_order_conflicts_are_detected():
    fields = {
        "requested_start": ExtractedValue(value="2026-12-03T08:00:00+07:00", confidence=0.95),
        "requested_end": ExtractedValue(value="2026-12-02T08:00:00+07:00", confidence=0.95),
    }
    assert _date_order_conflicts(fields) == {"requested_start", "requested_end"}


def test_handoff_summary_includes_confirmed_data_deadline_and_request_reference():
    fields = {
        "planned_pickup_at": ExtractedValue(
            value="2026-12-02T08:00:00+07:00", confidence=1.0, status="CONFIRMED"),
        "delivery_address": ExtractedValue(
            value="Hải Phòng", confidence=0.95, status="EXTRACTED"),
    }
    summary = _build_handoff_summary(
        "Giao hàng cần báo giá", service_type="TRANSPORT", intent="QUOTE", fields=fields,
        missing=[], questions={}, unclear_points=[], priority={"level": "NORMAL", "reasons": []},
        request_code="REQ-000123",
    )
    assert "Dữ liệu đã xác nhận: thời gian lấy hàng" in summary
    assert "Deadline/thời điểm: thời gian lấy hàng" in summary
    assert "REQ-000123" in summary
    assert len(summary) <= 1500

    guarded = _build_handoff_summary(
        "Bên em sẽ giao chắc chắn hôm nay.", service_type="TRANSPORT", intent="QUOTE",
        fields=fields, missing=[], questions={}, unclear_points=[],
        priority={"level": "NORMAL", "reasons": []}, request_code="REQ-000123",
    )
    assert "sẽ giao" not in guarded.casefold()


def test_existing_field_conflict_question_is_not_filtered():
    questions = _validated_clarification_questions(
        "TRANSPORT", ["planned_pickup_at"],
        {"delivery_address": "Điểm giao là A hay B?", "irrelevant": "Bỏ qua"},
        conflicting_fields=["delivery_address"],
    )
    assert questions["delivery_address"] == "Điểm giao là A hay B?"
    assert "irrelevant" not in questions
    assert "planned_pickup_at" in questions


def test_question_about_present_non_conflicting_field_is_filtered():
    questions = _validated_clarification_questions(
        "TRANSPORT", [], {"delivery_address": "Xác nhận địa chỉ?"}
    )
    assert questions == {}


def test_unsafe_or_overlong_clarification_is_replaced_with_neutral_question():
    questions = _validated_clarification_questions(
        "TRANSPORT", [], {"delivery_address": "Chắc chắn bên em sẽ giao hôm nay?"},
        conflicting_fields=["delivery_address"],
    )
    assert "chắc chắn" not in questions["delivery_address"].casefold()
    assert "sẽ giao" not in questions["delivery_address"].casefold()
    assert _is_safe_clarification_question(questions["delivery_address"])
    assert not _is_safe_clarification_question("x" * 251)


def test_service_fields_enforce_core_date_and_warehouse_line_shapes():
    assert _valid_service_value("requested_start", "2026-12-02T08:00:00+07:00")
    assert not _valid_service_value("requested_start", "tomorrow morning")
    assert _valid_service_value("min_capacity_kg", 2000)
    assert not _valid_service_value("min_capacity_kg", 2.5)
    assert _valid_service_value("transport_required", False)
    assert not _valid_service_value("transport_required", "yes")
    assert _valid_service_value("lines", [{
        "item_code": "ITEM-1", "item_name": "Hàng", "expected_qty": 3, "unit_code": "BOX",
    }])
    assert not _valid_service_value("lines", [{"item_name": "Hàng", "expected_qty": 0}])


def test_fake_classifier_asks_for_service_when_type_is_ambiguous():
    call = SimpleNamespace(untrusted={"customer_request": "Tôi cần hỗ trợ một chuyến hàng"})
    output = fake_handler(call)
    assert output["service_type"] == "UNKNOWN"
    assert "service_type" in output["clarification_questions"]


def test_ai1_intake_returns_content_duplicate_candidates_without_contact_data(ai, login, make_request):
    existing = make_request()
    message = "Cần vận tải linh kiện máy, lấy hàng tại Cảng Cát Lái, giao đến Khu công nghiệp Tân Bình."

    response = ai.post(
        "/ai/intake/analyze", headers=login("sal1"),
        json={"message": message, "contact": {}},
    )

    assert response.status_code == 200, response.text
    data = response.json()["similar_requests"]
    match = next(item for item in data["matches"] if item["code"] == existing["code"])
    assert match["match_method"] == "CONTENT_HEURISTIC"
    assert match["reasons"] == ["CONTENT_SIMILARITY"]
    assert {"pickup_address", "delivery_address"} <= set(match["matched_fields"])
    assert "0908 777 666" not in str(data)


def test_ai1_intake_does_not_suggest_unrelated_request_as_content_duplicate(ai, login, make_request):
    existing = make_request()
    message = "Cần vận tải hoa tươi, lấy tại Bến xe Cần Thơ và giao đến Đà Lạt."

    response = ai.post(
        "/ai/intake/analyze", headers=login("sal1"),
        json={"message": message, "contact": {}},
    )

    assert response.status_code == 200, response.text
    assert existing["code"] not in {
        candidate["code"] for candidate in response.json()["similar_requests"]["matches"]
    }


def test_sal_review_creates_immutable_snapshot_and_updates_pending_proposal(ai, login, provider):
    message = "Tôi là Nguyễn An, chở hàng từ Hà Nội đến Hải Phòng, 100 kg, lấy 2026-12-02T08:00:00+07:00. Gọi 0908 777 666."
    provider.on(FEATURE, lambda call: {
        "normalized_text": message,
        "normalization_changes": [],
        "service_type": "TRANSPORT",
        "service_type_confidence": 0.95,
        "intent": "QUOTE",
        "intent_confidence": 0.95,
        "extracted_fields": {
            "pickup_address": {"value": "Hà Nội", "source_text": "Hà Nội", "confidence": 0.95},
            "delivery_address": {"value": "Hải Phòng", "source_text": "Hải Phòng", "confidence": 0.95},
            "cargo_description": {"value": "Hàng", "source_text": "hàng", "confidence": 0.95},
            "cargo_weight_kg": {"value": 100, "source_text": "100 kg", "confidence": 0.95},
            "planned_pickup_at": {
                "value": "2026-12-02T08:00:00+07:00",
                "source_text": "2026-12-02T08:00:00+07:00",
                "confidence": 0.95,
            },
        },
        "unclear_points": [],
        "clarification_questions": {},
        "handoff_summary": "Yêu cầu vận tải cần báo giá.",
    })
    contact = {
        "name": "Công ty Hà Nội",
        "contact_name": "Nguyễn An",
        "phone": "0908 777 666",
        "email": "an@example.test",
    }
    analyzed = ai.post(
        "/ai/intake/analyze", headers=login("sal1"),
        json={"message": message, "contact": contact},
    )
    assert analyzed.status_code == 200, analyzed.text
    original = analyzed.json()["result"]
    action = analyzed.json()["pending_action"]
    assert action and action["method"] == "POST"
    assert analyzed.json()["contact_evidence"]["phone"]["value"] == "0908 777 666"
    assert analyzed.json()["contact_evidence"]["contact_name"]["value"] == "Nguyễn An"
    assert "contact" not in original["output"]
    assert "contact_evidence" not in original["output"]
    stored_original = ai.get(f"/ai/results/{original['code']}", headers=login("sal1")).json()["output"]
    assert "0908 777 666" not in str(stored_original)
    assert "Nguyễn An" not in str(stored_original)
    assert "[PII_REDACTED]" in stored_original["normalized_text"]

    reviewed = ai.patch(
        f"/ai/intake/pending-actions/{action['code']}/review", headers=login("sal1"),
        json={
            "result_code": original["code"],
            "result_version": original["result_version"],
            "corrections": {
                "normalized_text": "Bản chuẩn hóa SAL",
                "extracted_fields": {"cargo_weight_kg": 101},
                "contact": {**contact, "phone": "0908 000 111"},
            },
        },
    )
    assert reviewed.status_code == 200, reviewed.text
    snapshot = reviewed.json()["result"]
    assert snapshot["code"] != original["code"]
    assert snapshot["subject_ref"] == original["subject_ref"]
    assert snapshot["output"]["normalized_text"] == "Bản chuẩn hóa SAL"
    assert snapshot["output"]["normalization_reviewed_by_sal"] is True
    assert snapshot["output"]["normalization_changes"] == []
    assert "contact" not in snapshot["output"]
    assert snapshot["output"]["extracted_fields"]["cargo_weight_kg"]["value"] == 101
    assert "0908 777 666" not in str(snapshot["feedback"])
    assert ai.get(f"/ai/results/{original['code']}", headers=login("sal1")).json()["output"] == stored_original
    assert reviewed.json()["pending_action"]["body"]["contact"]["phone"] == "0908 000 111"
    assert reviewed.json()["pending_action"]["body"]["service_data"]["cargo_weight_kg"] == 101
    stored_snapshot = ai.get(f"/ai/results/{snapshot['code']}", headers=login("sal1")).json()["output"]

    legacy_route_review = ai.patch(
        f"/ai/intake/pending-actions/{action['code']}/fields", headers=login("sal1"),
        json={
            "result_code": snapshot["code"],
            "result_version": snapshot["result_version"],
            "corrections": {"cargo_weight_kg": 102},
        },
    )
    assert legacy_route_review.status_code == 200, legacy_route_review.text
    latest = legacy_route_review.json()["result"]
    assert latest["code"] != snapshot["code"]
    assert latest["output"]["extracted_fields"]["cargo_weight_kg"]["value"] == 102
    assert ai.get(f"/ai/results/{snapshot['code']}", headers=login("sal1")).json()["output"] == stored_snapshot

    reclassified = ai.patch(
        f"/ai/intake/pending-actions/{action['code']}/review", headers=login("sal1"),
        json={
            "result_code": latest["code"],
            "result_version": latest["result_version"],
            "corrections": {"service_type": "RENTAL"},
        },
    )
    assert reclassified.status_code == 200, reclassified.text
    rejected_action = ai.get(f"/ai/pending-actions/{action['code']}", headers=login("sal1")).json()
    assert rejected_action["status"] == "REJECTED"
    assert rejected_action["body"]["service_data"] == {}
    assert reclassified.json()["result"]["output"]["extracted_fields"] == {}


def test_reviewing_existing_request_keeps_patch_action_and_saves_handoff(ai, login, provider, make_request):
    request = make_request()
    message = "Cần xác nhận lại lịch giao Hải Phòng. Gọi 0908 777 666."
    provider.on(FEATURE, lambda call: {
        "normalized_text": message,
        "normalization_changes": [],
        "service_type": "TRANSPORT",
        "service_type_confidence": 0.95,
        "intent": "CHANGE",
        "intent_confidence": 0.95,
        "extracted_fields": {
            "delivery_address": {
                "value": "Hải Phòng", "source_text": "Hải Phòng", "confidence": 0.95,
            },
        },
        "unclear_points": ["Khách chưa chốt khung giờ giao."],
        "clarification_questions": {},
        "handoff_summary": "Tóm tắt ban đầu, gọi 0908 777 666.",
    })
    analyzed = ai.post(
        "/ai/intake/analyze", headers=login("sal1"),
        json={"message": message, "request_code": request["code"]},
    )
    assert analyzed.status_code == 200, analyzed.text
    original = analyzed.json()["result"]
    action = analyzed.json()["pending_action"]
    assert action and action["method"] == "PATCH"
    assert original["output"]["field_conflicts"]["delivery_address"] == {
        "current": "Khu công nghiệp Tân Bình", "proposed": "Hải Phòng",
    }
    assert "delivery_address" in original["output"]["conflicting_fields"]
    assert "REQ-" + request["code"].split("-")[-1] in original["output"]["handoff_summary"]
    assert "2026-12-02T08:00:00+07:00" in original["output"]["handoff_summary"]
    assert "Tóm tắt ban đầu" in action["body"]["clarification"]
    assert "0908 777 666" not in action["body"]["clarification"]
    stored_original = ai.get(f"/ai/results/{original['code']}", headers=login("sal1")).json()["output"]
    assert "0908 777 666" not in str(stored_original)

    updated = ai.patch(
        f"/ai/intake/pending-actions/{action['code']}/review", headers=login("sal1"),
        json={
            "result_code": original["code"],
            "result_version": original["result_version"],
            "corrections": {
                "handoff_summary": "Tóm tắt SAL đã sửa, gọi 0908 777 666.",
                "unclear_points": ["Khách xác nhận giờ giao cần được gọi lại."],
            },
        },
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["pending_action"]["status"] == "PENDING"
    assert "Tóm tắt SAL đã sửa" in updated.json()["pending_action"]["body"]["clarification"]
    assert "0908 777 666" not in updated.json()["pending_action"]["body"]["clarification"]
    assert "Khách xác nhận giờ giao cần được gọi lại." in updated.json()["pending_action"]["body"]["clarification"]
    assert updated.json()["result"]["output"]["handoff_summary"] == "Tóm tắt SAL đã sửa, gọi 0908 777 666."
    assert "0908 777 666" not in str(updated.json()["result"]["feedback"])
    assert ai.get(f"/ai/results/{original['code']}", headers=login("sal1")).json()["output"] == stored_original


# ---------- Giờ không kèm múi giờ hiểu là giờ Việt Nam ----------

from datetime import datetime, timezone

from ai_service.intake import _priority, _same_field_value

NOW = datetime(2026, 12, 1, 1, 0, tzinfo=timezone.utc)  # 08:00 ngày 01/12 giờ Việt Nam


def _pickup(value):
    return {"planned_pickup_at": ExtractedValue(value=value, confidence=0.95)}


def test_priority_reads_naive_deadline_as_vietnam_time():
    # 07:30 sáng mai giờ Việt Nam là còn 23,5 giờ; nếu hiểu là UTC thì thành 30,5 giờ.
    assert _priority("Cần lấy hàng", NOW, _pickup("2026-12-02T07:30:00"))["reasons"] == ["DEADLINE_WITHIN_24_HOURS"]
    assert _priority("Cần lấy hàng", NOW, _pickup("2026-12-03T07:30:00"))["reasons"] == ["DEADLINE_WITHIN_48_HOURS"]


def test_priority_ignores_naive_deadline_already_passed_in_vietnam_time():
    # 07:00 hôm nay giờ Việt Nam đã qua; nếu hiểu là UTC thì thành còn 6 giờ.
    out = _priority("Cần lấy hàng", NOW, _pickup("2026-12-01T07:00:00"))
    assert out == {"level": "NORMAL", "reasons": []}


def test_naive_and_utc_times_are_compared_on_vietnam_time():
    # 08:00 giờ Việt Nam là 01:00Z, sớm hơn 03:00Z: không sai thứ tự.
    fields = {
        "requested_start": ExtractedValue(value="2026-12-02T08:00:00", confidence=0.95),
        "requested_end": ExtractedValue(value="2026-12-02T03:00:00Z", confidence=0.95),
    }
    assert _date_order_conflicts(fields) == set()
    assert _same_field_value("requested_start", "2026-12-02T08:00:00", "2026-12-02T01:00:00Z") is True
    assert _same_field_value("requested_start", "2026-12-02T08:00:00", "2026-12-02T08:00:00Z") is False
