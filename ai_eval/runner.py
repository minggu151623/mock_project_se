"""Chạy một tập case và ghi báo cáo kèm phiên bản. Mỗi phần tự viết hàm predict và hàm score.

Chạy mẫu:
    .venv/bin/python -m ai_eval.runner ai_eval/examples/smoke.jsonl --predict ai_eval.examples.smoke:predict \
        --score ai_eval.examples.smoke:score --versions prompt=v1 --out ai_eval/reports
"""

from __future__ import annotations

import argparse
import hashlib
import importlib
import json
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable


def load_cases(path: str | Path) -> list[dict]:
    cases = []
    for n, line in enumerate(Path(path).read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        case = json.loads(line)
        if "id" not in case or "input" not in case or "expected" not in case:
            raise ValueError(f"Dòng {n}: case cần có id, input, expected")
        cases.append(case)
    ids = [c["id"] for c in cases]
    if len(ids) != len(set(ids)):
        raise ValueError("Mã case bị trùng")
    return cases


def run(cases: list[dict], predict: Callable[[dict], dict], score: Callable[[list[dict]], dict], *,
        versions: dict, dataset: str) -> dict:
    rows = []
    for case in cases:
        started = time.monotonic()
        try:
            output, error = predict(case["input"]), None
        except Exception as exc:  # một case lỗi không dừng cả lần chạy
            output, error = None, f"{type(exc).__name__}: {exc}"
        rows.append({"id": case["id"], "group": case.get("group", "default"), "expected": case["expected"],
                     "output": output, "error": error, "latency_ms": int((time.monotonic() - started) * 1000)})
    groups = sorted({r["group"] for r in rows})
    latencies = sorted(r["latency_ms"] for r in rows)
    return {
        "dataset": dataset,
        "dataset_sha256": _sha(cases),
        "versions": versions,
        "ran_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "cases": len(rows),
        "errors": sum(1 for r in rows if r["error"]),
        "latency_p95_ms": latencies[int(0.95 * (len(latencies) - 1))] if latencies else 0,
        "overall": score([r for r in rows if not r["error"]]),
        "by_group": {g: score([r for r in rows if r["group"] == g and not r["error"]]) for g in groups},
        "failures": [r for r in rows if r["error"] or not _passed(r)][:50],
    }


def _passed(row: dict) -> bool:
    return row["output"] == row["expected"]


def _sha(cases: list[dict]) -> str:
    return hashlib.sha256(json.dumps(cases, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


def _load(ref: str) -> Callable:
    module, _, name = ref.partition(":")
    return getattr(importlib.import_module(module), name)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Chạy eval offline cho một tính năng AI")
    ap.add_argument("dataset")
    ap.add_argument("--predict", required=True, help="module:hàm nhận input trả output")
    ap.add_argument("--score", required=True, help="module:hàm nhận danh sách row trả dict metric")
    ap.add_argument("--versions", nargs="*", default=[], help="kind=version, ví dụ prompt=v2 model=gemini-3.5-flash-lite")
    ap.add_argument("--out", default="ai_eval/reports")
    args = ap.parse_args(argv)
    versions = dict(v.split("=", 1) for v in args.versions)
    report = run(load_cases(args.dataset), _load(args.predict), _load(args.score), versions=versions,
                 dataset=args.dataset)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    name = Path(args.dataset).stem + "_" + "_".join(f"{k}-{v}" for k, v in sorted(versions.items()))
    path = out / f"{name or 'report'}.json"
    path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"report": str(path), "overall": report["overall"], "errors": report["errors"]},
                     ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
