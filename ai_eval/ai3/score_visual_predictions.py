"""Score IDP predictions against a frozen visual-corpus gold manifest."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import unicodedata
from pathlib import Path

from ai_eval.metrics import macro_f1, per_label, precision_recall_f1


def _read(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def _norm(value):
    if value is None:
        return None
    if isinstance(value, (int, float)):
        return str(int(value)) if float(value).is_integer() else str(value)
    value = unicodedata.normalize("NFKC", str(value)).casefold().strip()
    if re.fullmatch(r"\d{1,2}[/-]\d{1,2}[/-]\d{4}", value):
        day, month, year = re.split(r"[/-]", value)
        return f"{int(day):02d}/{int(month):02d}/{year}"
    digits = re.sub(r"\D", "", value)
    return digits if digits and not re.search(r"[a-zA-Z]", value) else re.sub(r"\s+", " ", value)


def score(gold_cases: list[dict], predictions: list[dict]) -> dict:
    pred_by_id = {row.get("id"): row for row in predictions}
    gold_ids = {row["id"] for row in gold_cases}
    if len(pred_by_id) != len(predictions) or set(pred_by_id) != gold_ids:
        raise ValueError("Prediction phải có đúng một dòng cho mỗi ID trong gold manifest")
    pairs = []
    field_totals = {name: {"correct": 0, "total": 0} for name in ("reference_code", "date", "amount_vnd", "quantity")}
    blocker_tp = blocker_fp = blocker_fn = blocker_tn = 0
    discrepancy_tp = discrepancy_fp = discrepancy_fn = discrepancy_tn = 0
    for case in gold_cases:
        expected, pred = case["expected"], pred_by_id[case["id"]]
        pairs.append((expected["document_type"], pred.get("document_type", "UNKNOWN")))
        fields = pred.get("fields") or {}
        for name, tally in field_totals.items():
            gold = expected["fields"].get(name)
            guess = fields.get(name)
            tally["total"] += 1
            tally["correct"] += _norm(gold) == _norm(guess)
        gold_blocker = bool(expected["required_missing"])
        predicted_blocker = bool(pred.get("blocking_fields"))
        if gold_blocker and predicted_blocker:
            blocker_tp += 1
        elif predicted_blocker:
            blocker_fp += 1
        elif gold_blocker:
            blocker_fn += 1
        else:
            blocker_tn += 1
        gold_discrepancy = bool(expected.get("expected_discrepancy"))
        predicted_discrepancy = bool(pred.get("discrepancy_detected"))
        if gold_discrepancy and predicted_discrepancy:
            discrepancy_tp += 1
        elif predicted_discrepancy:
            discrepancy_fp += 1
        elif gold_discrepancy:
            discrepancy_fn += 1
        else:
            discrepancy_tn += 1
    class_pairs = [(a, b) for a, b in pairs]
    return {
        "documents": len(gold_cases),
        "classification_macro_f1": macro_f1(class_pairs),
        "classification_by_type": per_label(class_pairs),
        "field_exact_match": {name: {"accuracy": t["correct"] / t["total"] if t["total"] else 0,
                                       "correct": t["correct"], "total": t["total"]}
                              for name, t in field_totals.items()},
        "required_field_blocker": {
            **precision_recall_f1(blocker_tp, blocker_fp, blocker_fn),
            "false_positive_rate": blocker_fp / (blocker_fp + blocker_tn) if blocker_fp + blocker_tn else 0,
            "tn": blocker_tn,
        },
        "record_discrepancy_detection": {
            **precision_recall_f1(discrepancy_tp, discrepancy_fp, discrepancy_fn),
            "false_positive_rate": discrepancy_fp / (discrepancy_fp + discrepancy_tn)
                                    if discrepancy_fp + discrepancy_tn else 0,
            "tn": discrepancy_tn,
        },
        "thresholds": {"classification_macro_f1": 0.95,
                       "core_field_exact_match": 0.95,
                       "blocking_error_recall": 0.95,
                       "blocking_error_false_positive_rate": 0.10},
    }


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--gold", type=Path, default=Path(__file__).parent / "visual_corpus/acceptance/cases.jsonl")
    ap.add_argument("--predictions", type=Path, required=True,
                    help="JSONL: id, document_type, fields, blocking_fields")
    ap.add_argument("--out", type=Path, default=Path(__file__).parent / "visual_corpus/acceptance/report.json")
    args = ap.parse_args()
    result = score(_read(args.gold), _read(args.predictions))
    result["gold_manifest_sha256"] = hashlib.sha256(args.gold.read_bytes()).hexdigest()
    result["predictions_sha256"] = hashlib.sha256(args.predictions.read_bytes()).hexdigest()
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"report": str(args.out), "documents": result["documents"],
                      "classification_macro_f1": result["classification_macro_f1"],
                      "blocker_recall": result["required_field_blocker"]["recall"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
