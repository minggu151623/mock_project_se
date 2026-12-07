"""Regression tests for AI3 document upload, access, extraction checks, and evidence rules."""

import json
from pathlib import Path
from datetime import date

import pytest

from ai_service import store
from ai_service.documents import files, processing
from ai_service.documents import config as idp_config
from ai_service.errors import ValidationFailed
from ai_service.features import AI3_DOCUMENT_PROCESSING

PDF = b"%PDF-1.7\nsynthetic file"
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 16
JPEG = b"\xff\xd8\xff" + b"synthetic image"


def analysis_headers(login, key="ai3-idempotency-key-001"):
    return {**login("sal1"), "Idempotency-Key": key}


@pytest.mark.parametrize("filename,data,content_type", [
    ("proof.pdf", PDF, "application/pdf"),
    ("proof.png", PNG, "image/png"),
    ("proof.jpg", JPEG, "image/jpeg"),
])
def test_upload_stores_only_valid_pdf_image_signatures(ai, ai_app, login, filename, data, content_type):
    response = ai.post("/ai/documents/upload", headers=login("sal1"),
                       files={"file": (filename, data, content_type)})
    assert response.status_code == 201, response.text
    saved = response.json()
    assert saved["content_type"] == content_type
    assert saved["size_bytes"] == len(data)
    path = Path(ai_app.state.settings.files_dir) / "idp"
    assert any(path.glob("*" + Path(filename).suffix))


def test_retried_upload_is_idempotent_for_same_owner_and_content(ai, ai_app, login):
    upload = lambda: ai.post("/ai/documents/upload", headers=login("sal1"),
                             files={"file": ("proof.png", PNG, "image/png")})
    first, retry = upload(), upload()
    assert first.status_code == retry.status_code == 201
    assert first.json()["code"] == retry.json()["code"]
    path = Path(ai_app.state.settings.files_dir) / "idp"
    assert len(list(path.glob("*.png"))) == 1


@pytest.mark.parametrize("filename,data", [
    ("proof.png", b"not an image"),
    ("proof.pdf", PNG),
    ("payload.exe.png", PNG),
    ("script.png", b"\x89PNG\r\n\x1a\n<script>alert(1)</script>"),
])
def test_upload_rejects_invalid_or_mismatched_files(ai, login, filename, data):
    response = ai.post("/ai/documents/upload", headers=login("sal1"),
                       files={"file": (filename, data, "application/octet-stream")})
    assert response.status_code == 422


def test_feature_disabled_blocks_document_upload(ai, ai_conn, clock, login):
    store.set_feature(ai_conn, AI3_DOCUMENT_PROCESSING.name, enabled=False,
                      reason="tạm dừng", actor="adm1", now=clock())
    response = ai.post("/ai/documents/upload", headers=login("sal1"),
                       files={"file": ("proof.png", PNG, "image/png")})
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "AI_FEATURE_DISABLED"


def test_role_without_idp_access_cannot_upload(ai, login):
    response = ai.post("/ai/documents/upload", headers=login("adm1"),
                       files={"file": ("proof.png", PNG, "image/png")})
    assert response.status_code == 403


def test_uploaded_file_is_private_to_uploader_or_manager(ai, login):
    uploaded = ai.post("/ai/documents/upload", headers=login("sal1"),
                       files={"file": ("proof.png", PNG, "image/png")})
    code = uploaded.json()["code"]
    assert ai.get(f"/ai/documents/{code}/content", headers=login("sal1")).status_code == 200
    assert ai.get(f"/ai/documents/{code}/content", headers=login("sal2")).status_code == 404
    assert ai.get(f"/ai/documents/{code}/content", headers=login("mgr1")).status_code == 200


def test_analysis_sends_original_media_through_gateway(ai, ai_app, login, provider, monkeypatch):
    monkeypatch.setattr(ai_app.state.core, "write", lambda *args, **kwargs: pytest.fail("AI3 không được ghi core"))
    uploaded = ai.post("/ai/documents/upload", headers=login("sal1"),
                       files={"file": ("proof.png", PNG, "image/png")})
    assert uploaded.status_code == 201, uploaded.text
    response = ai.post("/ai/documents/analyze", headers=analysis_headers(login),
                       json={"document_code": uploaded.json()["code"]})
    assert response.status_code == 200, response.text
    call = provider.calls[-1]
    assert len(call.media) == 1
    assert call.media[0].mime_type == "image/png"
    assert call.media[0].data == PNG
    assert response.json()["run"]["status"] == "SUCCEEDED"
    assert response.json()["run"]["attempt_no"] == 1


def test_analysis_idempotency_replays_same_result_and_rejects_key_reuse(ai, login, provider):
    uploaded = ai.post("/ai/documents/upload", headers=login("sal1"),
                       files={("file"): ("proof.png", PNG, "image/png")})
    code = uploaded.json()["code"]
    headers = analysis_headers(login, "ai3-idempotency-replay-001")
    first = ai.post("/ai/documents/analyze", headers=headers, json={"document_code": code})
    replay = ai.post("/ai/documents/analyze", headers=headers, json={"document_code": code})
    assert first.status_code == replay.status_code == 200
    assert first.json()["result"]["code"] == replay.json()["result"]["code"]
    assert first.json()["run"]["code"] == replay.json()["run"]["code"]
    assert len(provider.calls) == 1
    changed = ai.post("/ai/documents/analyze", headers=headers,
                      json={"document_code": code, "incident_description": "khác nội dung"})
    assert changed.status_code == 409
    assert changed.json()["error"]["code"] == "IDEMPOTENCY_KEY_REUSED"


def test_feedback_retry_does_not_append_duplicate_ai3_review(ai, login, provider):
    uploaded = ai.post("/ai/documents/upload", headers=login("sal1"),
                       files={"file": ("proof.png", PNG, "image/png")})
    result = ai.post("/ai/documents/analyze", headers=analysis_headers(login),
                     json={"document_code": uploaded.json()["code"]}).json()["result"]
    body = {"decision": "ACCEPT", "result_version": result["result_version"]}
    first = ai.post(f"/ai/results/{result['code']}/feedback", headers=login("sal1"), json=body)
    replay = ai.post(f"/ai/results/{result['code']}/feedback", headers=login("sal1"), json=body)
    assert first.status_code == replay.status_code == 200
    assert len(replay.json()["feedback"]) == 1


def test_gemini_requires_explicit_external_processing_acknowledgement(ai, ai_app, login, provider):
    uploaded = ai.post("/ai/documents/upload", headers=login("sal1"),
                       files={"file": ("proof.png", PNG, "image/png")})
    ai_app.state.gateway.provider.name = "gemini"
    response = ai.post("/ai/documents/analyze", headers=analysis_headers(login),
                       json={"document_code": uploaded.json()["code"]})
    assert response.status_code == 422
    assert response.json()["error"]["details"]["field"] == "external_data_approved"
    assert provider.calls == []


def test_analysis_requires_exactly_one_document_source(ai, login):
    response = ai.post("/ai/documents/analyze", headers=analysis_headers(login), json={})
    assert response.status_code == 422


def test_fake_provider_records_unreadable_file_without_guessing(ai, login):
    uploaded = ai.post("/ai/documents/upload", headers=login("sal1"),
                       files={"file": ("proof.png", PNG, "image/png")})
    code = uploaded.json()["code"]
    response = ai.post("/ai/documents/analyze", headers=analysis_headers(login), json={"document_code": code})
    assert response.status_code == 200, response.text
    data = response.json()["extraction"]
    assert data["document_type"] == "UNKNOWN"
    assert not data["fields"]
    assert data["checks"]["completeness"] == "PROFILE_NOT_CONFIGURED"
    assert data["summary_points"] == []


def test_consistency_uses_configured_tolerance_and_required_fields(monkeypatch):
    monkeypatch.setenv("AI_IDP_REQUIRED_FIELDS_JSON", json.dumps({
        "INVOICE": ["invoice_number", "amount_vnd", "order_code"],
    }))
    monkeypatch.setenv("AI_IDP_AMOUNT_TOLERANCE_VND", "2000")
    document = {
        "document_type": "INVOICE",
        "fields": [
            {"name": "invoice_number", "value": "INV-1", "confidence": 0.99, "source": {}},
            {"name": "amount_vnd", "value": "1.002.000", "confidence": 0.9, "source": {"excerpt": "1.002.000"}},
            {"name": "order_code", "value": "ORD-000001", "confidence": 0.95, "source": {"excerpt": "ORD-000001"}},
        ],
        "unreadable_fields": [],
    }
    checks = processing.check_against_record(
        document, {"total_vnd": 1_000_000, "order_code": "ORD-000001"},
    )
    assert checks["completeness"] == "COMPLETE"
    assert checks["comparable_fields"] == 2
    assert checks["consistent"] is True
    assert checks["amount_tolerance_vnd"] == 2_000
    assert checks["warnings"] == []


def test_consistency_reports_both_values_when_rule_fails(monkeypatch):
    monkeypatch.setenv("AI_IDP_REQUIRED_FIELDS_JSON", "{\"INVOICE\":[\"amount_vnd\"]}")
    checks = processing.check_against_record(
        {"document_type": "INVOICE", "fields": [
            {"name": "amount_vnd", "value": "1200", "confidence": 0.9,
             "source": {"excerpt": "1.200 VND"}},
        ], "unreadable_fields": []},
        {"total_vnd": 1000}, tolerance_vnd=0,
    )
    assert checks["consistent"] is False
    assert checks["warnings"][0]["rule"] == "CORE_VALUE_MISMATCH"
    assert checks["warnings"][0]["document_value"] == "1200"
    assert checks["warnings"][0]["record_value"] == 1000


def test_unanchored_extraction_and_summary_are_removed():
    output = {
        "fields": [{"name": "amount_vnd", "value": "5000", "source": {"excerpt": ""}}],
        "unreadable_fields": [],
        "summary_points": [{"text": "Không có nguồn", "source": {"excerpt": ""}}],
    }
    filtered = processing._retain_grounded_output(output)
    assert filtered["fields"][0]["value"] is None
    assert filtered["unreadable_fields"] == ["amount_vnd"]
    assert filtered["summary_points"] == []


def test_low_confidence_value_is_flagged_for_human_review(monkeypatch):
    monkeypatch.setenv("AI_IDP_REVIEW_CONFIDENCE", "0.8")
    checks = processing.check_against_record({
        "document_type": "INVOICE",
        "fields": [{"name": "amount_vnd", "value": "5000", "confidence": 0.6,
                    "source": {"excerpt": "5.000 VND"}}],
        "unreadable_fields": [],
    }, None)
    assert checks["review_required"] is True
    assert checks["confidence_review"][0]["rule"] == "LOW_CONFIDENCE"
    assert checks["confidence_review"][0]["severity"] == "WARNING"


def test_configured_missing_required_field_is_blocking(monkeypatch):
    monkeypatch.setenv("AI_IDP_REQUIRED_FIELDS_JSON", '{"INVOICE":["invoice_number","amount_vnd"]}')
    checks = processing.check_against_record({
        "document_type": "INVOICE", "fields": [], "unreadable_fields": [],
    }, None)
    assert checks["completeness"] == "NEEDS_REVIEW"
    assert {issue["field"] for issue in checks["blocking_issues"]} == {"invoice_number", "amount_vnd"}
    assert all(issue["severity"] == "BLOCKING" for issue in checks["blocking_issues"])


def test_active_template_requires_version_status_dates_and_scope(monkeypatch):
    monkeypatch.delenv("AI_IDP_REQUIRED_FIELDS_JSON", raising=False)
    monkeypatch.setenv("AI_IDP_TEMPLATES_JSON", json.dumps({"INVOICE": {
        "template_id": "INV-STD", "version": "3", "status": "ACTIVE",
        "effective_from": "2026-01-01", "effective_until": "2026-12-31",
        "access_scope": ["SAL", "FIN"], "required_fields": ["invoice_number", "amount_vnd"],
        "blocking_fields": ["invoice_number"], "warning_fields": ["amount_vnd"],
        "optional_fields": ["payment_method"], "amount_tolerance_vnd": 1000,
    }}))
    active = idp_config.active_templates_by_type(date(2026, 12, 2))
    assert active["INVOICE"]["version"] == "3"
    assert idp_config.active_templates_by_type(date(2027, 1, 1)) == {}
    checks = processing.check_against_record({
        "document_type": "INVOICE", "classification_confidence": 0.99,
        "fields": [{"name": "invoice_number", "value": "INV-1", "confidence": 0.99,
                    "source": {"excerpt": "INV-1"}}], "items": [], "quality_warnings": [],
        "unreadable_fields": [],
    }, None, user_roles=frozenset({"DSP"}), as_of=date(2026, 12, 2))
    assert checks["completeness"] == "TEMPLATE_OUT_OF_SCOPE"
    assert checks["template"] is None
    assert checks["review_required"] is True


def test_active_template_separates_blocking_and_warning_fields(monkeypatch):
    monkeypatch.delenv("AI_IDP_REQUIRED_FIELDS_JSON", raising=False)
    monkeypatch.setenv("AI_IDP_TEMPLATES_JSON", json.dumps({"INVOICE": {
        "template_id": "INV-STD", "version": "3", "status": "ACTIVE",
        "effective_from": "2026-01-01", "access_scope": ["SAL"],
        "required_fields": ["invoice_number", "amount_vnd"],
        "blocking_fields": ["invoice_number"], "warning_fields": ["seller_tax_code"],
        "optional_fields": ["payment_method"], "amount_tolerance_vnd": 500,
    }}))
    checks = processing.check_against_record({
        "document_type": "INVOICE", "classification_confidence": 0.99,
        "fields": [], "items": [], "quality_warnings": [], "unreadable_fields": [],
    }, None, user_roles=frozenset({"SAL"}), as_of=date(2026, 12, 2))
    assert {row["field"] for row in checks["blocking_issues"]} == {"invoice_number"}
    assert {row["field"] for row in checks["warnings"]} == {"amount_vnd", "seller_tax_code"}
    assert checks["template_fields"]["optional"] == ["payment_method"]


def test_line_items_keep_grounding_and_quality_warnings_trigger_review():
    output = {
        "fields": [],
        "items": [
            {"description": "Thùng hàng", "quantity": "2", "unit": "kiện",
             "unit_price_vnd": "1000", "amount_vnd": "2000", "kilometers": None,
             "confidence": 0.6, "source": {"excerpt": "Thùng hàng 2 kiện"}},
            {"description": "Không có nguồn", "quantity": "3", "unit": None,
             "unit_price_vnd": None, "amount_vnd": None, "kilometers": None,
             "confidence": 0.99, "source": {}},
        ],
        "quality_warnings": ["BLUR"], "unreadable_fields": [], "summary_points": [],
    }
    retained = processing._retain_grounded_output(output)
    assert retained["items"][0]["quantity"] == "2"
    assert retained["items"][1]["quantity"] is None
    checks = processing.check_against_record({
        **retained, "document_type": "DELIVERY_PROOF", "classification_confidence": 0.5,
    }, None)
    assert checks["quality_review_required"] is True
    assert checks["classification_review"] is True
    assert checks["confidence_review"][0]["rule"] == "LOW_CONFIDENCE"


def test_core_comparison_covers_customer_plate_and_line_quantity():
    checks = processing.check_against_record({
        "document_type": "DELIVERY_PROOF", "classification_confidence": 0.99,
        "fields": [
            {"name": "customer_name", "value": "Công ty Á", "confidence": 0.99, "source": {"excerpt": "Công ty Á"}},
            {"name": "vehicle_plate", "value": "51A-123.45", "confidence": 0.99, "source": {"excerpt": "51A-123.45"}},
            {"name": "quantity", "value": "2", "confidence": 0.99, "source": {"excerpt": "2 kiện"}},
        ], "items": [], "quality_warnings": [], "unreadable_fields": [],
    }, {"customer": "Công ty A", "plate": "51A12345", "quantity": 3})
    assert checks["comparable_fields"] == 3
    assert [issue["field"] for issue in checks["warnings"]] == ["quantity"]
    assert checks["warnings"][0]["document_value"] == "2"
    assert checks["warnings"][0]["record_value"] == 3


def test_amount_tolerance_does_not_hide_quantity_mismatch_in_nested_core_data(monkeypatch):
    monkeypatch.setenv("AI_IDP_AMOUNT_TOLERANCE_VND", "1000")
    checks = processing.check_against_record({
        "document_type": "INVOICE", "classification_confidence": 0.99,
        "fields": [
            {"name": "customer_name", "value": "Công ty A", "confidence": 0.99, "source": {"excerpt": "Công ty A"}},
            {"name": "quantity", "value": "2", "confidence": 0.99, "source": {"excerpt": "2 kiện"}},
            {"name": "amount_vnd", "value": "100000", "confidence": 0.99, "source": {"excerpt": "100.000"}},
        ], "items": [], "quality_warnings": [], "unreadable_fields": [],
    }, {"customer": {"name": "Công ty A"}, "line_items": [{"quantity": 3}], "total_vnd": 100500})
    assert checks["comparable_fields"] == 3
    assert [issue["field"] for issue in checks["warnings"]] == ["quantity"]


def test_summary_must_have_source_and_quality_flags_are_schema_bounded(ai, login, provider):
    uploaded = ai.post("/ai/documents/upload", headers=login("sal1"),
                       files={"file": ("proof.png", PNG, "image/png")})
    provider.on("ai3_document_processing", lambda call: {
        "document_type": "DELIVERY_PROOF", "classification_confidence": 0.98,
        "fields": [], "items": [], "quality_warnings": ["BLUR"],
        "unreadable_fields": [], "summary_points": [
            {"text": "Đã giao 2 kiện", "source": {"page": 1, "excerpt": "Đã giao 2 kiện"}}
        ],
    })
    result = ai.post("/ai/documents/analyze", headers=analysis_headers(login),
                     json={"document_code": uploaded.json()["code"]}).json()
    note_body = {"result_code": result["result"]["code"], "summary_points": [
        {"text": "Nhân viên đã duyệt: giao đủ 2 kiện", "source": {"page": 1,
         "excerpt": "Đã giao 2 kiện", "x": None, "y": None, "width": None, "height": None}}
    ]}
    saved = ai.post(f"/ai/documents/{uploaded.json()['code']}/notes", headers=login("sal1"), json=note_body)
    assert saved.status_code == 201, saved.text
    assert saved.json()["summary_points"][0]["text"].startswith("Nhân viên đã duyệt")
    replay = ai.post(f"/ai/documents/{uploaded.json()['code']}/notes", headers=login("sal1"), json=note_body)
    assert replay.json()["code"] == saved.json()["code"]
    assert len(ai.get(f"/ai/documents/{uploaded.json()['code']}/notes", headers=login("sal1")).json()["items"]) == 1


def test_summary_note_rejects_forged_source(ai, login, provider):
    uploaded = ai.post("/ai/documents/upload", headers=login("sal1"),
                       files={"file": ("proof.png", PNG, "image/png")})
    provider.on("ai3_document_processing", lambda call: {
        "document_type": "DELIVERY_PROOF", "classification_confidence": 0.98,
        "fields": [], "items": [], "quality_warnings": [], "unreadable_fields": [],
        "summary_points": [{"text": "Có nguồn", "source": {"page": 1, "excerpt": "Có nguồn"}}],
    })
    result = ai.post("/ai/documents/analyze", headers=analysis_headers(login),
                     json={"document_code": uploaded.json()["code"]}).json()
    response = ai.post(f"/ai/documents/{uploaded.json()['code']}/notes", headers=login("sal1"), json={
        "result_code": result["result"]["code"],
        "summary_points": [{"text": "Bịa thêm", "source": {"page": 1, "excerpt": "Không có trong kết quả"}}],
    })
    assert response.status_code == 422


def test_document_retry_limit_and_pipeline_version_rerun(ai_conn, clock):
    from ai_service.documents import runs
    from ai_service.errors import Conflict

    for _ in range(runs.MAX_ATTEMPTS):
        run = runs.start(ai_conn, source_ref="IDP-000001", username="sal1",
                         prompt_version="p1", rule_version="r1", now=clock())
        assert run["status"] == "RUNNING"
        failed = runs.finish(ai_conn, run["code"], now=clock(), error_code="MODEL_TIMEOUT")
        assert failed["status"] == "FAILED"
    with pytest.raises(Conflict) as exc:
        runs.start(ai_conn, source_ref="IDP-000001", username="sal1",
                   prompt_version="p1", rule_version="r1", now=clock())
    assert exc.value.code == "IDP_RETRY_LIMIT"
    next_pipeline = runs.start(ai_conn, source_ref="IDP-000001", username="sal1",
                               prompt_version="p2", rule_version="r1", now=clock())
    assert next_pipeline["attempt_no"] == 1


def test_file_size_limit_is_applied_before_storing():
    with pytest.raises(ValidationFailed):
        files.validate_file("large.png", PNG + b"x" * files.MAX_BYTES)


# ---------- AI-NFR-03: tài liệu dài chạy nền, hiện trạng thái, không tạo lần chạy trùng ----------

LONG_PDF = b"%PDF-1.7\n" + b"0" * 1_000_100


def _upload_long_pdf(ai, login):
    response = ai.post("/ai/documents/upload", headers=login("sal1"),
                       files={"file": ("bo-chung-tu.pdf", LONG_PDF, "application/pdf")})
    assert response.status_code == 201, response.text
    return response.json()["code"]


def test_long_pdf_runs_in_background_and_reports_status(ai, ai_app, login, provider):
    queued = []
    ai_app.state.idp_background_runner = queued.append  # giữ việc lại để kiểm trạng thái RUNNING
    code = _upload_long_pdf(ai, login)
    headers = analysis_headers(login, "ai3-background-key-0001")

    started = ai.post("/ai/documents/analyze", headers=headers, json={"document_code": code})
    assert started.status_code == 202, started.text
    run = started.json()["run"]
    assert started.json()["background"] is True and run["status"] == "RUNNING"
    status_path = started.json()["status_path"]
    assert ai.get(status_path, headers=login("sal1")).json()["run"]["status"] == "RUNNING"

    # Gửi lại cùng khóa hoặc khóa khác khi đang chạy: không tạo lần chạy thứ hai.
    again = ai.post("/ai/documents/analyze", headers=headers, json={"document_code": code})
    assert again.status_code == 202 and again.json()["run"]["code"] == run["code"]
    other = ai.post("/ai/documents/analyze", headers=analysis_headers(login, "ai3-background-key-0002"),
                    json={"document_code": code})
    assert other.status_code == 409 and other.json()["error"]["code"] == "IDP_RUN_IN_PROGRESS"
    assert len(queued) == 1

    queued.pop()()  # chạy việc nền
    done = ai.get(status_path, headers=login("sal1")).json()
    assert done["run"]["status"] == "SUCCEEDED" and done["result"]["code"] == done["run"]["result_code"]
    assert done["extraction"] == done["result"]["output"]
    # Người khác không xem được lần chạy của mình.
    assert ai.get(status_path, headers=login("sal2")).status_code == 404


def test_background_failure_is_recorded_on_run(ai, ai_app, login, provider):
    queued = []
    ai_app.state.idp_background_runner = queued.append
    code = _upload_long_pdf(ai, login)

    def boom(call):
        raise RuntimeError("model down")

    provider.on(AI3_DOCUMENT_PROCESSING.name, boom)
    started = ai.post("/ai/documents/analyze", headers=analysis_headers(login, "ai3-background-key-0003"),
                      json={"document_code": code})
    assert started.status_code == 202
    queued.pop()()
    run = ai.get(started.json()["status_path"], headers=login("sal1")).json()["run"]
    assert run["status"] == "FAILED" and run["error_code"]


def test_small_document_still_runs_synchronously_and_mode_can_be_forced(ai, ai_app, login, provider):
    ai_app.state.idp_background_runner = lambda task: task()
    small = ai.post("/ai/documents/upload", headers=login("sal1"),
                    files={"file": ("proof.pdf", PDF, "application/pdf")}).json()["code"]
    sync = ai.post("/ai/documents/analyze", headers=analysis_headers(login, "ai3-background-key-0004"),
                   json={"document_code": small})
    assert sync.status_code == 200 and sync.json()["run"]["status"] == "SUCCEEDED"
    forced = ai.post("/ai/documents/analyze", headers=analysis_headers(login, "ai3-background-key-0005"),
                     json={"document_code": small, "run_mode": "background", "incident_description": "Kiểm lại"})
    assert forced.status_code == 202
    assert ai.get(forced.json()["status_path"], headers=login("sal1")).json()["run"]["status"] == "SUCCEEDED"


def test_env_example_templates_are_valid(monkeypatch):
    """Template mẫu trong ai_service/.env.example phải đọc được, để người chạy demo chép dùng ngay."""
    line = next(line for line in (Path(__file__).resolve().parents[1] / ".env.example").read_text(encoding="utf-8")
                .splitlines() if line.startswith("AI_IDP_TEMPLATES_JSON="))
    monkeypatch.setenv("AI_IDP_TEMPLATES_JSON", line.split("=", 1)[1])
    active = idp_config.active_templates_by_type(date(2026, 12, 2))
    assert {"DELIVERY_PROOF", "INVOICE", "WAREHOUSE_RECEIPT"} <= set(active)
