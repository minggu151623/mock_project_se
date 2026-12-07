"""Bộ đánh giá dự thảo Section 1: đủ cỡ SRS, tái tạo được, scorer chạy đủ chỉ số SRI-01/03/04/05."""

import json
from pathlib import Path

from ai_eval.ai1 import generate_acceptance
from ai_eval.ai1.eval_acceptance import predict, same_value, score
from ai_eval.runner import load_cases, run

DATASET = Path(generate_acceptance.__file__).with_name("sri_acceptance.jsonl")


def test_dataset_has_srs_size_and_is_reproducible():
    cases = load_cases(str(DATASET))
    assert len(cases) >= 100  # SRI-01
    assert sum(1 for c in cases if c["expected"]["missing_fields"]) >= 50  # SRI-05
    assert {c["expected"]["service_type"] for c in cases} == {"TRANSPORT", "RENTAL", "WAREHOUSE", "UNKNOWN"}
    assert [json.dumps(c, ensure_ascii=False) for c in generate_acceptance.build()] == \
        DATASET.read_text(encoding="utf-8").splitlines()


def test_value_matching_rules():
    assert same_value("planned_pickup_at", "2026-12-20T15:30:00+07:00", "2026-12-20T08:30:00Z")
    assert not same_value("planned_pickup_at", "2026-12-20T15:30:00+07:00", "2026-12-20T15:00:00+07:00")
    assert same_value("cargo_weight_kg", 1500, "1500.0") and not same_value("cargo_weight_kg", 1500, 1200)
    assert same_value("phone", "+84 903 222 111", "0903222111")
    assert same_value("pickup_address", "Cảng Cát Lái", "cang cat lai, TP.HCM")


def test_scorer_reports_every_srs_metric_on_offline_baseline():
    report = run(load_cases(str(DATASET)), predict, score, versions={"provider": "fake"}, dataset="sri")
    assert report["errors"] == 0
    m = report["overall"]
    for key in ("sri01_wrong_identity_or_quantity", "sri01_numbers_preserved_rate", "sri03_macro_f1",
                "sri03_confusion_matrix", "sri04_per_field", "sri04_srs_fields_f1", "sri05_question_coverage"):
        assert key in m
    # Tính chất an toàn phải giữ cả với baseline: không điền sai số liệu/định danh, không câu hỏi hứa hẹn.
    assert m["sri01_wrong_identity_or_quantity"] == 0
    assert m["sri01_numbers_preserved_rate"] == 1.0
    assert m["sri05_unsafe_questions"] == 0


def test_prompt_names_every_canonical_field_and_value_format(tmp_path):
    """Model thật tự đặt khóa (pickup_time, weight...) nếu prompt không nêu tên chuẩn, và rule sẽ loại hết trường."""
    from datetime import datetime
    from zoneinfo import ZoneInfo

    from ai_service import intake
    from ai_service.auth import AIUser
    from ai_service.config import Settings
    from ai_service.db import connect, init_db
    from ai_service.limits import Limiter
    from ai_service.llm import FakeProvider, LLMGateway

    settings = Settings(db_path=str(tmp_path / "ai.db"), files_dir=str(tmp_path / "files"))
    conn = connect(settings.db_path)
    init_db(conn)
    provider = FakeProvider()
    provider.on(intake.FEATURE, intake.fake_handler)
    gateway = LLMGateway(provider, settings, Limiter(settings))
    intake.call_model(conn, gateway=gateway, user=AIUser("sal1", frozenset({"SAL"}), token=""),
                      message="Cần xe chở 2 tấn gạo từ Long An về Quận 7.", current=None,
                      now=datetime(2026, 12, 1, 9, tzinfo=ZoneInfo("Asia/Ho_Chi_Minh")))
    prompt = provider.calls[-1].user_message
    for name in intake.ALL_SERVICE_FIELDS:
        assert name in prompt
    assert "ISO 8601" in prompt and "+07:00" in prompt
