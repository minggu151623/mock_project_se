"""Chấm Section 1 theo chỉ số SRS trên `sri_acceptance.jsonl` (bộ dự thảo, chờ SAL/Process Owner duyệt).

Chạy đúng chuỗi của `intake.py`: gọi model qua `LLMGateway` (che PII như thật) → `validate_output` →
`prepare_review`. Provider lấy theo biến môi trường như dịch vụ AI: mặc định `fake` (chạy offline, chỉ là
baseline kỹ thuật); đặt `AI_LLM_PROVIDER=gemini` và `AI_GEMINI_API_KEY` để chấm model thật.
Key miễn phí của AI Studio bị giới hạn khoảng 15 yêu cầu/phút: đặt `AI_EVAL_MIN_INTERVAL_S=4.5` để giãn nhịp;
gặp RATE_LIMITED hoặc HTTP_503 script tự chờ rồi thử lại (tối đa `AI_EVAL_RATE_RETRIES`, mặc định 3 lần).

    .venv/bin/python -m ai_eval.runner ai_eval/ai1/sri_acceptance.jsonl \\
        --predict ai_eval.ai1.eval_acceptance:predict --score ai_eval.ai1.eval_acceptance:score \\
        --versions prompt=ai1-intake-v4 --out ai_eval/reports

Chỉ số:
- SRI-01: số giá trị sai ở trường định danh/số lượng (SRS: 0); bản chuẩn hóa giữ đủ các con số của bản gốc.
  Tỉ lệ SAL chấp nhận bản chuẩn hóa (≥ 90%) cần SAL chấm, script không thay được.
- SRI-03: Macro F1 loại dịch vụ (SRS ≥ 0,85) và confusion matrix; độ chính xác ý định.
- SRI-04: precision/recall/F1 từng trường; SRS cần F1 ≥ 0,90 cho điện thoại, ngày giờ, khối lượng.
- SRI-05: trên các case thiếu trường, tỉ lệ trường thiếu có câu hỏi (SRS ≥ 95%); không câu hỏi nào hứa hẹn.
  Điểm SAL chấm ≥ 4/5 cần người chấm.
"""

from __future__ import annotations

import os
import re
import tempfile
import time
import unicodedata
from datetime import datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from ai_eval.metrics import confusion_matrix, macro_f1
from ai_service import intake
from ai_service.auth import AIUser
from ai_service.config import Settings
from ai_service.db import connect, init_db
from ai_service.errors import AIUnavailable
from ai_service.limits import Limiter
from ai_service.llm import FakeProvider, LLMGateway, build_provider

NOW = datetime(2026, 12, 1, 9, 0, tzinfo=ZoneInfo("Asia/Ho_Chi_Minh"))
TIME_FIELDS = ("planned_pickup_at", "committed_end", "requested_start", "requested_end", "expected_in_at",
               "expected_out_at")
QUANTITY_FIELDS = ("cargo_weight_kg", "min_capacity_kg", "lines")
SRS_F1_FIELDS = ("phone", "time", "cargo_weight_kg")
_STATE: dict[str, Any] = {}
RETRYABLE = {"RATE_LIMITED", "HTTP_503"}  # quá hạn mức phút hoặc Gemini quá tải tạm thời


def _runtime():
    if not _STATE:
        settings = Settings.from_env()
        tmp = tempfile.mkdtemp(prefix="ai1-eval-")
        settings = settings.__class__(**{**settings.__dict__, "db_path": str(Path(tmp) / "ai.db"),
                                         "files_dir": str(Path(tmp) / "files")})
        conn = connect(settings.db_path)
        init_db(conn)
        provider = build_provider(settings)
        if isinstance(provider, FakeProvider):
            provider.on(intake.FEATURE, intake.fake_handler)
        _STATE.update(conn=conn, gateway=LLMGateway(provider, settings, Limiter(settings)),
                      user=AIUser("eval_sal", frozenset({"SAL"}), token=""), provider=provider.name)
    return _STATE


def _call_model(rt: dict, message: str):
    """Gọi model, giãn nhịp theo AI_EVAL_MIN_INTERVAL_S và thử lại khi provider báo RATE_LIMITED/HTTP_503."""
    interval = float(os.environ.get("AI_EVAL_MIN_INTERVAL_S", "0"))
    retries = int(os.environ.get("AI_EVAL_RATE_RETRIES", "3"))
    for attempt in range(retries + 1):
        wait = rt.get("last_call", 0.0) + interval - time.monotonic()
        if wait > 0:
            time.sleep(wait)
        rt["last_call"] = time.monotonic()
        try:
            return intake.call_model(rt["conn"], gateway=rt["gateway"], user=rt["user"], message=message,
                                     current=None, now=NOW)
        except AIUnavailable as exc:
            if (exc.details or {}).get("provider_error") not in RETRYABLE or attempt == retries:
                raise
            time.sleep(30 * (attempt + 1))
    raise AssertionError("unreachable")


def predict(inp: dict) -> dict:
    rt = _runtime()
    message = inp["text"]
    output, versions = _call_model(rt, message)
    checked = intake.validate_output(message, output, None, NOW)
    review = intake.prepare_review(output, checked, None)
    questions = review.get("clarification_questions") or {}
    return {
        "provider": rt["provider"],
        "service_type": checked["service_type"], "intent": checked["intent"],
        "fields": {k: v.value for k, v in checked["extracted"].items()},
        "contact": {k: v["value"] for k, v in intake._extract_contact_evidence(message).items()},
        "missing_fields": checked["missing_fields"],
        "question_fields": sorted(questions),
        "unsafe_questions": sum(bool(intake.UNSAFE_COMMITMENT_RE.search(q)) for q in questions.values()),
        "original_text": message, "normalized_text": checked["normalized_text"],
    }


# ---------- so khớp giá trị ----------


def _plain(value: Any) -> str:
    text = unicodedata.normalize("NFD", str(value or "").casefold().replace("đ", "d"))
    return " ".join("".join(c for c in text if unicodedata.category(c) != "Mn").split())


def _digits(value: Any) -> str:
    d = re.sub(r"\D", "", str(value or ""))
    return "0" + d[2:] if d.startswith("84") else d


def _time(value: Any) -> datetime | None:
    try:
        dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=ZoneInfo("Asia/Ho_Chi_Minh"))


def _number(value: Any) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def same_value(name: str, gold: Any, got: Any) -> bool:
    if name in TIME_FIELDS:
        a, b = _time(gold), _time(got)
        return a is not None and b is not None and a == b
    if name in ("cargo_weight_kg", "min_capacity_kg"):
        a, b = _number(gold), _number(got)
        return a is not None and b is not None and abs(a - b) < 0.5
    if name == "lines":
        if not isinstance(got, list):
            return False
        want = sorted((_plain(x["item_code"]), int(x["expected_qty"])) for x in gold)
        have = []
        for x in got:
            try:
                have.append((_plain(x.get("item_code")), int(x.get("expected_qty"))))
            except (TypeError, ValueError, AttributeError):
                return False
        return sorted(have) == want
    if name == "phone":
        return _digits(gold) == _digits(got)
    if name == "email":
        return str(gold).strip().casefold() == str(got).strip().casefold()
    a, b = _plain(gold), _plain(got)  # địa chỉ, mô tả, loại xe, mục đích: một bên chứa bên kia
    return bool(a and b) and (a in b or b in a)


def _f1(tp: int, fp: int, fn: int) -> dict:
    p = tp / (tp + fp) if tp + fp else 1.0
    r = tp / (tp + fn) if tp + fn else 1.0
    return {"precision": round(p, 4), "recall": round(r, 4),
            "f1": round(2 * p * r / (p + r), 4) if p + r else 0.0, "support": tp + fn}


def score(rows: list[dict]) -> dict:
    ok = [r for r in rows if r["output"]]
    service_pairs = [(r["expected"]["service_type"], r["output"]["service_type"]) for r in ok]
    intent_ok = sum(r["expected"]["intent"] == r["output"]["intent"] for r in ok)

    counts: dict[str, list[int]] = {}
    wrong_identity_or_qty: list[str] = []
    numbers_lost: list[str] = []
    for r in ok:
        gold = {**r["expected"]["fields"], **r["expected"].get("contact", {})}
        got = {**r["output"]["fields"], **r["output"].get("contact", {})}
        for name in set(gold) | set(got):
            bucket = "time" if name in TIME_FIELDS else name
            tp_fp_fn = counts.setdefault(bucket, [0, 0, 0])
            if name in got and name in gold and same_value(name, gold[name], got[name]):
                tp_fp_fn[0] += 1
                continue
            if name in got:
                tp_fp_fn[1] += 1
                if name in gold and name in (*QUANTITY_FIELDS, "phone", "email"):
                    wrong_identity_or_qty.append(f"{r['id']}:{name}")
            if name in gold:
                tp_fp_fn[2] += 1
        original_numbers = re.findall(r"\d+", r["output"]["original_text"])
        normalized = r["output"]["normalized_text"]
        if any(n not in normalized for n in original_numbers):
            numbers_lost.append(r["id"])

    per_field = {name: _f1(*c) for name, c in sorted(counts.items())}

    sri05 = [r for r in ok if r["expected"]["missing_fields"]]
    need = sum(len(r["expected"]["missing_fields"]) for r in sri05)
    asked = sum(len(set(r["expected"]["missing_fields"]) & set(r["output"]["question_fields"])) for r in sri05)
    unsafe = sum(r["output"]["unsafe_questions"] for r in ok)

    return {
        "n": len(rows), "errors": len(rows) - len(ok),
        "provider": ok[0]["output"]["provider"] if ok else None,
        "sri01_wrong_identity_or_quantity": len(wrong_identity_or_qty),
        "sri01_wrong_examples": wrong_identity_or_qty[:10],
        "sri01_numbers_preserved_rate": round(1 - len(numbers_lost) / len(ok), 4) if ok else 0.0,
        "sri03_macro_f1": round(macro_f1(service_pairs), 4) if service_pairs else 0.0,
        "sri03_confusion_matrix": confusion_matrix(service_pairs) if service_pairs else {},
        "intent_accuracy": round(intent_ok / len(ok), 4) if ok else 0.0,
        "sri04_per_field": per_field,
        "sri04_srs_fields_f1": {k: per_field.get(k, {}).get("f1") for k in SRS_F1_FIELDS},
        "sri05_cases": len(sri05),
        "sri05_question_coverage": round(asked / need, 4) if need else 1.0,
        "sri05_unsafe_questions": unsafe,
    }
