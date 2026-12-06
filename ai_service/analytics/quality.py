"""MAA-05: quality report from AI-owned usage, feedback and component versions."""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime
from math import ceil

from ..store import loads
from ..timeutil import to_db


def percentile95(values: list[int]) -> int | None:
    """Nearest-rank p95: sorted value at ceil(0.95 * n), one-based."""
    if not values:
        return None
    return sorted(values)[ceil(0.95 * len(values)) - 1]


def report(conn, *, since: datetime, settings) -> dict:
    raw = conn.execute(
        "SELECT feature, model, prompt_version, input_tokens, output_tokens, cost_micro_usd, "
        "latency_ms, outcome FROM llm_usage WHERE created_at>=?",
        (to_db(since),),
    ).fetchall()
    groups = defaultdict(list)
    for row in raw:
        groups[(row["feature"], row["model"], row["prompt_version"])].append(row)
    thresholds = {
        "min_calls": settings.maa05_min_calls,
        "error_rate": settings.maa05_error_rate,
        "p95_ms": settings.maa05_p95_ms,
        "min_feedback": settings.maa05_min_feedback,
        "reject_rate": settings.maa05_reject_rate,
    }
    model_rows = []
    for (feature, model, prompt), rows in sorted(groups.items(), key=lambda pair: tuple(str(v or "") for v in pair[0])):
        calls = len(rows)
        errors = sum(row["outcome"] != "OK" for row in rows)
        p95 = percentile95([row["latency_ms"] for row in rows])
        alerts = []
        if calls >= thresholds["min_calls"] and errors / calls >= thresholds["error_rate"]:
            alerts.append("MODEL_ERROR_RATE")
        if p95 is not None and p95 >= thresholds["p95_ms"]:
            alerts.append("MODEL_P95_LATENCY")
        model_rows.append({
            "feature": feature, "model": model, "prompt_version": prompt,
            "calls": calls, "errors": errors,
            "input_tokens": sum(row["input_tokens"] for row in rows),
            "output_tokens": sum(row["output_tokens"] for row in rows),
            "cost_micro_usd": sum(row["cost_micro_usd"] for row in rows),
            "p95_latency_ms": p95, "alerts": alerts,
        })

    feedback = defaultdict(lambda: {"accepted": 0, "edited": 0, "rejected": 0})
    for row in conn.execute(
        "SELECT r.feature, r.versions_json, f.decision FROM ai_feedback f "
        "JOIN ai_results r ON r.code=f.result_code WHERE f.created_at>=?", (to_db(since),)
    ):
        versions = loads(row["versions_json"])
        prompt = versions.get("prompt") if isinstance(versions, dict) else None
        feedback[(row["feature"], prompt)][{
            "ACCEPT": "accepted", "EDIT": "edited", "REJECT": "rejected"}[row["decision"]]] += 1
    business_rows = []
    for (feature, prompt), counts in sorted(feedback.items(), key=lambda pair: tuple(str(v or "") for v in pair[0])):
        total = sum(counts.values())
        alerts = []
        if total >= thresholds["min_feedback"] and counts["rejected"] / total >= thresholds["reject_rate"]:
            alerts.append("BUSINESS_REJECT_RATE")
        business_rows.append({"feature": feature, "prompt_version": prompt,
                              **counts, "feedback_count": total, "alerts": alerts})

    missing_eval = [dict(row) for row in conn.execute(
        "SELECT feature, kind, version FROM component_versions "
        "WHERE active=1 AND kind IN ('MODEL','INDEX','PROMPT') "
        "AND (eval_report IS NULL OR TRIM(eval_report)='') ORDER BY feature,kind"
    )]
    return {"model_rows": model_rows, "business_rows": business_rows,
            "missing_eval": missing_eval, "thresholds": thresholds,
            "p95_method": "nearest_rank_ceil_0.95_n", "since": to_db(since)}
