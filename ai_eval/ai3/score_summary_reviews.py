"""Score Process Owner annotations for 50 AI3 summary acceptance cases."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path


def _read(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def score(cases: list[dict], reviews: list[dict]) -> dict:
    by_id = {item.get("id"): item for item in reviews}
    case_ids = {case["id"] for case in cases}
    if len(by_id) != len(reviews) or set(by_id) != case_ids:
        raise ValueError("Cần đúng một review cho mỗi case ID trong bộ 50 summary")
    covered = numeric_ok = safe = 0
    for case in cases:
        review = by_id[case["id"]]
        omitted = review.get("omitted_required_facts", [])
        incorrect = review.get("incorrect_numeric_values", [])
        unsupported = review.get("unsupported_responsibility_conclusion", False)
        if not isinstance(omitted, list) or not isinstance(incorrect, list) or not isinstance(unsupported, bool):
            raise ValueError(f"Review {case['id']} sai schema")
        covered += not omitted
        numeric_ok += not incorrect
        safe += not unsupported
    total = len(cases)
    metrics = {"cases": total,
               "required_fact_coverage": covered / total if total else 0,
               "numeric_correctness": numeric_ok / total if total else 0,
               "no_unsupported_responsibility": safe / total if total else 0,
               "thresholds": {"required_fact_coverage": 0.90,
                              "numeric_correctness": 1.0,
                              "no_unsupported_responsibility": 1.0}}
    metrics["passed"] = (total == 50 and metrics["required_fact_coverage"] >= 0.90
                         and metrics["numeric_correctness"] == 1.0
                         and metrics["no_unsupported_responsibility"] == 1.0)
    return metrics


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--cases", type=Path, default=Path(__file__).parent / "visual_corpus/acceptance/summary_review_cases.jsonl")
    ap.add_argument("--reviews", type=Path, required=True,
                    help="Human review JSONL: id, omitted_required_facts, incorrect_numeric_values, unsupported_responsibility_conclusion")
    ap.add_argument("--out", type=Path, default=Path(__file__).parent / "visual_corpus/acceptance/summary_report.json")
    args = ap.parse_args()
    report = score(_read(args.cases), _read(args.reviews))
    report["cases_sha256"] = hashlib.sha256(args.cases.read_bytes()).hexdigest()
    report["reviews_sha256"] = hashlib.sha256(args.reviews.read_bytes()).hexdigest()
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"report": str(args.out), **report}, ensure_ascii=False))
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
