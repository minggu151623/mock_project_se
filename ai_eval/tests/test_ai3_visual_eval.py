import pytest

from ai_eval.ai3.score_visual_predictions import score
from ai_eval.ai3.score_summary_reviews import score as score_summaries


def _case(case_id, *, missing=False, kind="INVOICE"):
    return {"id": case_id, "expected": {
        "document_type": kind,
        "fields": {"reference_code": "ORD-000001", "date": "02/12/2026",
                   "amount_vnd": None if missing else "1.200.000", "quantity": "3"},
        "required_missing": ["amount_vnd"] if missing else [],
        "expected_discrepancy": False,
    }}


def test_visual_scorer_accepts_normalized_values_and_counts_blockers():
    cases = [_case("A-1"), _case("A-2", missing=True)]
    predictions = [
        {"id": "A-1", "document_type": "INVOICE", "fields": {
            "reference_code": "ORD-000001", "date": "2/12/2026", "amount_vnd": "1200000", "quantity": 3},
         "blocking_fields": []},
        {"id": "A-2", "document_type": "INVOICE", "fields": {
            "reference_code": "ORD-000001", "date": "02-12-2026", "amount_vnd": None, "quantity": "3"},
         "blocking_fields": ["amount_vnd"]},
    ]
    report = score(cases, predictions)
    assert report["classification_macro_f1"] == 1.0
    assert all(item["accuracy"] == 1.0 for item in report["field_exact_match"].values())
    assert report["required_field_blocker"]["recall"] == 1.0
    assert report["required_field_blocker"]["false_positive_rate"] == 0.0


def test_visual_scorer_rejects_missing_or_duplicate_prediction_ids():
    with pytest.raises(ValueError, match="đúng một dòng"):
        score([_case("A-1")], [])
    with pytest.raises(ValueError, match="đúng một dòng"):
        score([_case("A-1")], [{"id": "A-1"}, {"id": "A-1"}])


def test_visual_scorer_measures_record_discrepancy_detection():
    cases = [_case("A-1"), _case("A-2")]
    cases[1]["expected"]["expected_discrepancy"] = True
    predictions = [
        {"id": "A-1", "document_type": "INVOICE", "fields": {}, "blocking_fields": [],
         "discrepancy_detected": False},
        {"id": "A-2", "document_type": "INVOICE", "fields": {}, "blocking_fields": [],
         "discrepancy_detected": True},
    ]
    report = score(cases, predictions)
    assert report["record_discrepancy_detection"]["recall"] == 1.0
    assert report["record_discrepancy_detection"]["false_positive_rate"] == 0.0


def test_summary_owner_reviews_are_scored_against_50_case_thresholds():
    cases = [{"id": f"S-{i:03d}"} for i in range(50)]
    reviews = [{"id": case["id"], "omitted_required_facts": ["date"] if i == 0 else [],
                "incorrect_numeric_values": [], "unsupported_responsibility_conclusion": False}
               for i, case in enumerate(cases)]
    report = score_summaries(cases, reviews)
    assert report["cases"] == 50
    assert report["required_fact_coverage"] == 0.98
    assert report["numeric_correctness"] == 1.0
    assert report["passed"] is True
