import json

import pytest

from ai_eval import metrics, runner
from ai_eval.examples import smoke


def test_macro_f1_and_confusion():
    pairs = [("A", "A"), ("A", "B"), ("B", "B"), ("B", "B")]
    assert metrics.accuracy(pairs) == 0.75
    table = metrics.per_label(pairs)
    assert table["A"]["recall"] == 0.5 and table["B"]["precision"] == pytest.approx(2 / 3)
    assert metrics.macro_f1(pairs) == pytest.approx((2 / 3 + 0.8) / 2)
    assert metrics.confusion_matrix(pairs) == {"labels": ["A", "B"], "rows": [[1, 1], [0, 2]]}


def test_field_scores_count_wrong_value_as_fp_and_fn():
    cases = [({"phone": "0908 777 666", "weight": 1200}, {"phone": "0908  777 666", "weight": 1000}),
             ({"phone": "0911"}, {})]
    s = metrics.field_scores(cases, ["phone", "weight"])
    assert s["phone"] == {"precision": 1.0, "recall": 0.5, "f1": pytest.approx(2 / 3), "tp": 1, "fp": 0, "fn": 1}
    assert s["weight"]["tp"] == 0 and s["weight"]["fp"] == 1 and s["weight"]["fn"] == 1


def test_recall_and_precision_at_k():
    cases = [({"POL-01"}, ["SOP-02", "POL-01", "FAQ-1"]), ({"TPL-9"}, ["A", "B", "C", "TPL-9"])]
    assert metrics.recall_at_k(cases, 3) == 0.5
    assert metrics.precision_at_k(cases, 3) == pytest.approx((1 / 3) / 2)


def test_runner_reports_versions_groups_and_errors(tmp_path):
    cases = runner.load_cases("ai_eval/examples/smoke.jsonl")
    report = runner.run(cases, smoke.predict, smoke.score, versions={"prompt": "v1"}, dataset="smoke")
    assert report["cases"] == 4 and report["errors"] == 0
    assert report["overall"]["macro_f1"] == 1.0
    assert set(report["by_group"]) == {"phone", "website"}
    assert report["versions"] == {"prompt": "v1"} and len(report["dataset_sha256"]) == 64

    def broken(inp):
        raise RuntimeError("model lỗi")

    bad = runner.run(cases, broken, smoke.score, versions={}, dataset="smoke")
    assert bad["errors"] == 4 and bad["failures"][0]["error"].startswith("RuntimeError")


def test_cli_writes_report(tmp_path):
    code = runner.main(["ai_eval/examples/smoke.jsonl", "--predict", "ai_eval.examples.smoke:predict",
                        "--score", "ai_eval.examples.smoke:score", "--versions", "prompt=v1", "--out", str(tmp_path)])
    assert code == 0
    report = json.loads((tmp_path / "smoke_prompt-v1.json").read_text(encoding="utf-8"))
    assert report["overall"]["n"] == 4


def test_duplicate_case_ids_are_rejected(tmp_path):
    p = tmp_path / "d.jsonl"
    p.write_text('{"id": 1, "input": {}, "expected": {}}\n{"id": 1, "input": {}, "expected": {}}\n')
    with pytest.raises(ValueError):
        runner.load_cases(p)
