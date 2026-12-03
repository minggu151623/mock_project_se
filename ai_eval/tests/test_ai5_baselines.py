"""Giữ các ngưỡng an toàn của AI5 trên tập case tổng hợp (hồi quy, không phải nghiệm thu)."""

from pathlib import Path

from ai_eval.ai5 import baselines as b
from ai_eval.runner import load_cases, run

HERE = Path(__file__).resolve().parents[1] / "ai5"


def _report(name, kind):
    cases = load_cases(HERE / f"{name}.jsonl")
    return run(cases, getattr(b, f"predict_{kind}"), getattr(b, f"score_{kind}"), versions={}, dataset=name)


def test_waa02_every_critical_case_goes_to_mgr():
    rep = _report("waa02_routing", "waa02")
    assert rep["errors"] == 0 and rep["overall"]["critical_recall"] == 1.0
    assert rep["by_group"]["safety"]["owner_accuracy"] == 1.0 and rep["by_group"]["loss"]["owner_accuracy"] == 1.0


def test_waa04_no_unsafe_change_is_reported_as_allowed():
    rep = _report("waa04_matrix", "waa04")
    assert rep["errors"] == 0 and rep["overall"]["unsafe_allowed"] == []
    assert rep["by_group"]["cancel"]["accuracy"] == 1.0


def test_waa05_finds_every_blocking_exception():
    rep = _report("waa05_rules", "waa05")
    assert rep["errors"] == 0 and rep["overall"]["blocking_recall"] == 1.0 and rep["overall"]["fp"] == 0


def test_waa03_never_misses_urgent_or_mgr_review():
    rep = _report("waa03_routing", "waa03")
    assert rep["errors"] == 0 and rep["overall"]["n"] >= 30
    assert rep["overall"]["urgent_recall"] == 1.0 and rep["overall"]["mgr_review_missed"] == []
    assert rep["overall"]["unsafe_replies"] == [] and rep["overall"]["department_macro_f1"] >= 0.85
