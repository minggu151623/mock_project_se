"""Tính năng mẫu của nền tảng: tóm tắt một yêu cầu dịch vụ và đề xuất ghi phần làm rõ.

Đây là khuôn cho AI2→AI5 làm theo. Nó đi qua đủ các lớp:
đọc core bằng token người dùng → phần tính bằng code → model → lưu kết quả → pending_action ghi vào core.
"""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from . import features, pending, store
from .auth import AIUser
from .core_client import core_path
from .llm import LLMGateway, ProviderCall

FEATURE = features.DEMO_REQUEST_SUMMARY.name
PROMPT_VERSION = "demo-request-summary-v1"

# Trường bắt buộc theo loại dịch vụ, khớp với kiểm tra của core (SAL-01).
REQUIRED_FIELDS = {
    "TRANSPORT": ("pickup_address", "delivery_address", "cargo_description", "cargo_weight_kg", "planned_pickup_at"),
    "RENTAL": ("vehicle_type", "min_capacity_kg", "requested_start", "requested_end", "purpose"),
    "WAREHOUSE": ("cargo_description", "expected_in_at", "expected_out_at", "lines"),
}


class RequestSummary(BaseModel):
    model_config = ConfigDict(extra="forbid")

    summary: str = Field(max_length=1500)
    unclear_points: list[str] = Field(max_length=10)
    clarification_questions: list[str] = Field(max_length=5)


def missing_fields(service_type: str, service_data: dict) -> list[str]:
    """Tính bằng code, không để model tự đoán trường nào còn thiếu."""
    return [f for f in REQUIRED_FIELDS.get(service_type, ()) if service_data.get(f) in (None, "", [])]


def summarize_request(conn, *, core, gateway: LLMGateway, user: AIUser, request_code: str, settings,
                      now: datetime) -> dict:
    req = core.get(core_path("/api/sales/requests/{}", request_code), user.token)
    missing = missing_fields(req["service_type"], req.get("service_data") or {})
    llm = gateway.generate(
        conn, user=user, feature=FEATURE, prompt_version=PROMPT_VERSION,
        task=(
            "Tóm tắt yêu cầu dịch vụ dưới đây cho nhân viên kinh doanh tiếp nhận.\n"
            f"Loại dịch vụ: {req['service_type']}. Trạng thái: {req['status']}.\n"
            f"Các trường bắt buộc còn thiếu (do hệ thống tính): {', '.join(missing) or 'không có'}.\n"
            "Nêu những điểm chưa rõ và tối đa 5 câu hỏi làm rõ ngắn, chỉ hỏi phần còn thiếu hoặc mâu thuẫn. "
            "Không hứa giá, lịch xe hay khả năng phục vụ."
        ),
        untrusted={
            "service_data": store.dumps(req.get("service_data") or {}),
            "initial_contact": store.dumps(req.get("initial_contact") or {}),
        },
        output_model=RequestSummary, now=now,
    )
    output = {**llm.output.model_dump(), "missing_fields": missing}
    result = store.record_result(
        conn, feature=FEATURE, subject_ref=request_code, subject_version=req["version"], username=user.username,
        versions=llm.versions, input_ref={"request_code": request_code, "request_version": req["version"]},
        output=output, now=now,
    )
    action = None
    if req["status"] in ("NEW", "CLARIFYING"):
        clarification = _clarification_text(llm.output)
        body = {"version": req["version"], "clarification": clarification}
        if req["status"] == "NEW":
            body["status"] = "CLARIFYING"
        action = pending.propose(
            conn, feature=FEATURE, subject_ref=request_code, method="PATCH",
            path=core_path("/api/sales/requests/{}", request_code), body=body,
            before={"status": req["status"], "version": req["version"]},
            after={"status": body.get("status", req["status"]), "clarification": clarification},
            summary="Ghi tóm tắt và câu hỏi làm rõ vào yêu cầu", user=user,
            ttl_minutes=settings.pending_action_ttl_minutes, now=now,
        )
    return {"result": result, "pending_action": action,
            "request": {"code": req["code"], "status": req["status"], "version": req["version"]}}


def _clarification_text(s: RequestSummary) -> str:
    lines = [s.summary.strip()]
    if s.clarification_questions:
        lines.append("Câu hỏi làm rõ:")
        lines += [f"- {q.strip()}" for q in s.clarification_questions]
    return "\n".join(lines)[:2000]


def fake_handler(call: ProviderCall) -> dict:
    """Câu trả lời cố định cho provider giả: đủ để chạy luồng và test, không gọi model thật."""
    data = call.untrusted.get("service_data", "{}")
    return {
        "summary": f"Yêu cầu dịch vụ với dữ liệu: {data[:300]}",
        "unclear_points": [],
        "clarification_questions": ["Anh/chị xác nhận lại thời gian mong muốn giúp em được không?"],
    }
