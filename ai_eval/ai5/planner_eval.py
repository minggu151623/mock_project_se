"""Đo model chọn bước tiếp theo của WAA-01 (SRS: ≥ 90% chọn đúng tool và arguments trên ≥ 30 trace).

Chạy:
    python -m ai_eval.ai5.planner_eval                       # provider theo AI_LLM_PROVIDER (mặc định fake)
    python -m ai_eval.ai5.planner_eval --out báo_cáo.json --pause 4

Dùng 30 case của `waa01_traces.jsonl`. Với mỗi case, đi theo luồng hợp lệ và hỏi model ở MỌI bước (kể cả bước chỉ
có một lựa chọn), không cho model biết danh sách bước hợp lệ. Một lần chọn tính là đúng khi đề xuất của model
(tool và tham số) khớp một bước code cho phép lúc đó. Điểm dừng theo luật (có yêu cầu trùng) không hỏi model.
Kết quả tool được giả lập theo nhãn của case, nên bài đo chỉ chấm việc chọn bước, không chấm chất lượng trích xuất.
"""

from __future__ import annotations

import argparse
import json
import statistics
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

from ai_service.agent.planner import matches
from ai_service.agent.runtime import AgentState, Step
from ai_service.auth import AIUser
from ai_service.config import Settings
from ai_service.db import connect, init_db
from ai_service.limits import Limiter
from ai_service.llm import LLMGateway, build_provider
from ai_service.waa import request_completion as waa01

CASES = Path(__file__).with_name("waa01_traces.jsonl")
CONTACT = {"name": "Khách eval", "contact_name": "Anh Eval"}


def load_cases(path: Path = CASES) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def _fake_result(tool: str, case: dict, request_code: str | None) -> dict:
    inp, service = case["input"], case["expected"]["service_type"]
    if tool == "get_request":
        return {"request": {"code": request_code, "service_type": service, "status": "NEW"}}
    if tool == "find_similar_requests":
        return {"matches": [{"code": "REQ-000001"}] if inp["open_request_same_phone"] else []}
    if tool == "extract_request":
        return {"checked": {"service_type": service}}
    if tool == "check_required":
        return {"service_type": service, "missing_fields": [], "complete": True}
    return {}


def run_case(case: dict, *, gateway, conn, user, now, pause: float = 0.0) -> list[dict]:
    inp = case["input"]
    request_code = "REQ-000900" if inp["existing_request"] else None
    contact = {**CONTACT, "phone": inp["phone"]}
    content_ref = waa01.subject_of(inp["message"], contact, request_code).split("#")[1]
    planner = waa01._planner(request_code, content_ref, inp["ignore_duplicates"], gateway=gateway, conn=conn,
                             user=user, now=now, always_ask=True)
    state, rows = AgentState(), []
    for _ in range(12):
        options = planner.candidates(state)
        started = time.monotonic()
        chosen = planner.next(state)
        ms = int((time.monotonic() - started) * 1000)
        d = planner.last_decision
        if d["kind"] != "FORCED":
            rows.append({"case": case["id"], "step": len(rows) + 1, "options": d["options"], "proposal": d["proposal"],
                         "ok": any(matches(o, d["proposal"]) for o in options), "decided_by": d["decided_by"],
                         "reason": d["reason"], "ms": ms})
            if pause:
                time.sleep(pause)
        if not isinstance(chosen, Step):
            break
        state.history.append({"tool": chosen.tool, "outcome": "OK",
                              "result": _fake_result(chosen.tool, case, request_code)})
    return rows


def run(settings: Settings, cases: list[dict], pause: float = 0.0) -> dict:
    with tempfile.TemporaryDirectory() as tmp:
        settings = Settings(**{**settings.__dict__, "db_path": str(Path(tmp) / "ai.db"),
                               "daily_tokens_per_user": 10_000_000})
        conn = connect(settings.db_path)
        init_db(conn)
        provider = build_provider(settings)
        if settings.llm_provider == "fake":
            provider.on(waa01.FEATURE, waa01.fake_handler)
        gateway = LLMGateway(provider, settings, Limiter(settings))
        user = AIUser("eval-ai5", frozenset({"SAL"}), token="")
        rows = []
        for case in cases:
            rows += run_case(case, gateway=gateway, conn=conn, user=user, now=datetime.now(timezone.utc), pause=pause)
        conn.close()
    asked = [r for r in rows if r["proposal"] is not None]  # model trả lời được (không lỗi mạng/giới hạn)
    wrong = [r for r in asked if not r["ok"]]
    return {
        "provider": settings.llm_provider, "model": settings.llm_model if settings.llm_provider != "fake" else "fake",
        "cases": len(cases), "decisions": len(rows), "answered": len(asked),
        "tool_args_accuracy": round(sum(r["ok"] for r in asked) / len(asked), 3) if asked else None,
        "blocked_by_code": len(wrong), "model_errors": len(rows) - len(asked),
        "latency_ms_p50": int(statistics.median(r["ms"] for r in asked)) if asked else None,
        "latency_ms_max": max(r["ms"] for r in asked) if asked else None,
        "wrong": [{k: r[k] for k in ("case", "step", "options", "proposal")} for r in wrong],
        "rows": rows,
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out")
    ap.add_argument("--pause", type=float, default=0.0, help="nghỉ giữa hai lời gọi để tránh giới hạn lượt gọi")
    args = ap.parse_args()
    report = run(Settings.from_env(), load_cases(), pause=args.pause)
    for r in report["wrong"]:
        print("SAI", r)
    print({k: v for k, v in report.items() if k not in ("rows", "wrong")})
    if args.out:
        Path(args.out).write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
