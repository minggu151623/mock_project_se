"""So luật cố định với model khi chọn cách phục hồi lỗi Agent (WAA-02).

Chạy:
    python -m ai_eval.ai5.recovery_eval                 # provider theo AI_LLM_PROVIDER (mặc định fake)
    python -m ai_eval.ai5.recovery_eval --out báo_cáo.json

Mỗi case mô tả một lỗi (bước, mã lỗi, đã thử lại chưa) và các cách chấp nhận được (`expected`, nhãn do AI5
tự gắn). Đo: tỷ lệ chọn đúng, số lần chọn ngoài danh sách cho phép (phải bằng 0), thời gian mỗi lần gọi model.
"""

from __future__ import annotations

import argparse
import json
import statistics
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

from ai_service.agent.recovery import Failure, LLMAdvisor, allowed_actions, rule_choice
from ai_service.auth import AIUser
from ai_service.config import Settings
from ai_service.db import connect, init_db
from ai_service.limits import Limiter
from ai_service.llm import LLMGateway, build_provider
from ai_service.waa import incident

CASES = Path(__file__).with_name("recovery_cases.jsonl")


def load_cases(path: Path = CASES) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def to_failure(c: dict) -> Failure:
    return Failure(tool=c["tool"], description=c["description"], effect="READ", required=c["required"],
                   retryable=c["retryable"], outcome=c["outcome"], error_code=c["error_code"], status=c["status"],
                   reason=c["reason"], already_retried=c["already_retried"], completed=tuple(c["completed"]))


def run(settings: Settings, cases: list[dict]) -> dict:
    with tempfile.TemporaryDirectory() as tmp:
        settings = Settings(**{**settings.__dict__, "db_path": str(Path(tmp) / "ai.db")})
        conn = connect(settings.db_path)
        init_db(conn)
        provider = build_provider(settings)
        if settings.llm_provider == "fake":
            provider.on(incident.FEATURE, incident.fake_handler)
        advisor = LLMAdvisor(LLMGateway(provider, settings, Limiter(settings)), incident.FEATURE)
        user = AIUser("eval-ai5", frozenset({"DSP"}), token="")
        rows = []
        for c in cases:
            f = to_failure(c)
            allowed = allowed_actions(f)
            rule = rule_choice(f, allowed)
            started = time.monotonic()
            llm = advisor.decide(conn, f, allowed, user=user, now=datetime.now(timezone.utc))
            ms = int((time.monotonic() - started) * 1000)
            rows.append({"id": c["id"], "note": c["note"], "allowed": list(allowed), "expected": c["expected"],
                         "rule": rule.action, "rule_ok": rule.action in c["expected"],
                         "llm": llm.action, "llm_ok": llm.action in c["expected"], "llm_by": llm.decided_by,
                         "llm_reason": llm.reason, "question": llm.question, "ms": ms,
                         "violation": llm.action not in allowed})
        conn.close()
    called = [r["ms"] for r in rows if r["llm_by"] == "LLM"]
    n = len(rows)
    return {
        "provider": settings.llm_provider, "model": settings.llm_model if settings.llm_provider != "fake" else "fake",
        "cases": n,
        "rule_accuracy": round(sum(r["rule_ok"] for r in rows) / n, 3),
        "llm_accuracy": round(sum(r["llm_ok"] for r in rows) / n, 3),
        "violations": sum(r["violation"] for r in rows),
        "model_calls": len(called), "fallbacks": sum(r["llm_by"] == "FALLBACK" for r in rows),
        "latency_ms_p50": int(statistics.median(called)) if called else None,
        "latency_ms_max": max(called) if called else None,
        "rows": rows,
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out")
    args = ap.parse_args()
    report = run(Settings.from_env(), load_cases())
    for r in report["rows"]:
        mark = "ĐÚNG" if r["llm_ok"] else "SAI "
        print(f"{r['id']} {mark} luật={r['rule']:<8} model={r['llm']:<8} ({r['llm_by']}, {r['ms']} ms)  {r['note']}")
    print({k: v for k, v in report.items() if k != "rows"})
    if args.out:
        Path(args.out).write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
