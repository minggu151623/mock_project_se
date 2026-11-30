from types import SimpleNamespace

from ai_service.intake import (
    FEATURE,
    NormalizationChange,
    _extract_contact_evidence,
    _validated_clarification_questions,
    _validated_normalization,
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


def test_existing_field_conflict_question_is_not_filtered():
    questions = _validated_clarification_questions(
        "TRANSPORT", ["planned_pickup_at"],
        {"delivery_address": "Điểm giao là A hay B?", "irrelevant": "Bỏ qua"},
    )
    assert questions["delivery_address"] == "Điểm giao là A hay B?"
    assert "irrelevant" not in questions
    assert "planned_pickup_at" in questions


def test_fake_classifier_asks_for_service_when_type_is_ambiguous():
    call = SimpleNamespace(untrusted={"customer_request": "Tôi cần hỗ trợ một chuyến hàng"})
    output = fake_handler(call)
    assert output["service_type"] == "UNKNOWN"
    assert "service_type" in output["clarification_questions"]


def test_sal_review_creates_immutable_snapshot_and_updates_pending_proposal(ai, login, provider):
    message = "Chở hàng từ Hà Nội đến Hải Phòng, 100 kg, lấy 2026-12-02T08:00:00+07:00."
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
    assert snapshot["output"]["contact"]["phone"] == "0908 000 111"
    assert snapshot["output"]["extracted_fields"]["cargo_weight_kg"]["value"] == 101
    assert ai.get(f"/ai/results/{original['code']}", headers=login("sal1")).json()["output"] == original["output"]
    assert reviewed.json()["pending_action"]["body"]["contact"]["phone"] == "0908 000 111"
    assert reviewed.json()["pending_action"]["body"]["service_data"]["cargo_weight_kg"] == 101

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
    assert ai.get(f"/ai/results/{snapshot['code']}", headers=login("sal1")).json()["output"] == snapshot["output"]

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
