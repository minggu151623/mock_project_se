"""Cấu hình đọc từ biến môi trường. Không ghi secret vào code hay log."""

from __future__ import annotations

import os
from dataclasses import dataclass, field


def _int(name: str, default: int) -> int:
    return int(os.environ.get(name, default))


def _float(name: str, default: float) -> float:
    return float(os.environ.get(name, default))


@dataclass(frozen=True)
class Settings:
    env: str = "dev"
    core_base_url: str = "http://127.0.0.1:8765"
    db_path: str = "ai_data/ai.db"
    files_dir: str = "ai_data/files"

    # Gọi core: timeout ngắn, retry giới hạn, circuit breaker (AI-NFR-02).
    core_timeout_s: float = 5.0
    core_read_retries: int = 2
    breaker_failure_threshold: int = 5
    breaker_cooldown_s: float = 30.0

    # Model. "fake" chạy offline, không gửi dữ liệu ra ngoài; dùng cho dev và test.
    # "gemini" gọi Google Gemini, cần API key.
    llm_provider: str = "fake"
    llm_model: str = "gemini-3.5-flash-lite"
    llm_timeout_s: float = 15.0  # Gemini yêu cầu deadline >= 10 giây; p95 <= 8 giây đo riêng.
    llm_max_output_tokens: int = 4000
    # Giá ước tính, micro-USD trên 1 triệu token, theo bảng giá gemini-3.5-flash-lite
    # ($0,30 input, $2,50 output). Chỉ để theo dõi chi phí (AI-NFR-06). Đổi model thì đổi giá.
    llm_price_in_per_mtok: int = 300_000
    llm_price_out_per_mtok: int = 2_500_000
    gemini_api_key: str | None = field(default=None, repr=False)

    # Giới hạn mặc định theo người dùng (AI-NFR-06). Từng tính năng có thể đặt riêng.
    requests_per_minute: int = 20
    daily_tokens_per_user: int = 200_000
    max_agent_steps: int = 10
    max_tool_retries: int = 1
    # Phục hồi khi bước Agent lỗi: LLM (model chọn trong danh sách cho phép), RULE (luật cố định), OFF (dừng ngay).
    agent_recovery: str = "LLM"
    # Chọn bước tiếp theo của Agent có planner (hiện WAA-01): CODE (thứ tự cố định) hoặc LLM (model đề xuất, code chặn).
    # Mặc định CODE: đo ngày 08/12/2026, LLM cho kết quả giống hệt nhưng chậm khoảng 2,5 lần và tốn gấp 3 lượt gọi
    # (ai_eval/ai5/PLANNER_SO_SANH.md).
    agent_planner: str = "CODE"

    pending_action_ttl_minutes: int = 30

    # Tài khoản dịch vụ cho job nền. ADM tạo trên màn ADM-02 của core.
    svc_username: str | None = field(default=None, repr=False)
    svc_password: str | None = field(default=None, repr=False)
    maa02_run_at: str = "07:00"
    maa05_min_calls: int = 20
    maa05_error_rate: float = 0.05
    maa05_p95_ms: int = 8000
    maa05_min_feedback: int = 10
    maa05_reject_rate: float = 0.20

    @classmethod
    def from_env(cls) -> "Settings":
        return cls(
            env=os.environ.get("AI_ENV", "dev"),
            core_base_url=os.environ.get("AI_CORE_BASE_URL", cls.core_base_url),
            db_path=os.environ.get("AI_DB_PATH", cls.db_path),
            files_dir=os.environ.get("AI_FILES_DIR", cls.files_dir),
            core_timeout_s=_float("AI_CORE_TIMEOUT_S", cls.core_timeout_s),
            core_read_retries=_int("AI_CORE_READ_RETRIES", cls.core_read_retries),
            breaker_failure_threshold=_int("AI_BREAKER_THRESHOLD", cls.breaker_failure_threshold),
            breaker_cooldown_s=_float("AI_BREAKER_COOLDOWN_S", cls.breaker_cooldown_s),
            llm_provider=os.environ.get("AI_LLM_PROVIDER", cls.llm_provider),
            llm_model=os.environ.get("AI_LLM_MODEL", cls.llm_model),
            llm_timeout_s=_float("AI_LLM_TIMEOUT_S", cls.llm_timeout_s),
            llm_max_output_tokens=_int("AI_LLM_MAX_OUTPUT_TOKENS", cls.llm_max_output_tokens),
            llm_price_in_per_mtok=_int("AI_LLM_PRICE_IN_PER_MTOK", cls.llm_price_in_per_mtok),
            llm_price_out_per_mtok=_int("AI_LLM_PRICE_OUT_PER_MTOK", cls.llm_price_out_per_mtok),
            gemini_api_key=os.environ.get("AI_GEMINI_API_KEY"),
            requests_per_minute=_int("AI_REQUESTS_PER_MINUTE", cls.requests_per_minute),
            daily_tokens_per_user=_int("AI_DAILY_TOKENS_PER_USER", cls.daily_tokens_per_user),
            max_agent_steps=_int("AI_MAX_AGENT_STEPS", cls.max_agent_steps),
            agent_recovery=os.environ.get("AI_AGENT_RECOVERY", cls.agent_recovery).upper(),
            agent_planner=os.environ.get("AI_AGENT_PLANNER", cls.agent_planner).upper(),
            pending_action_ttl_minutes=_int("AI_PENDING_TTL_MINUTES", cls.pending_action_ttl_minutes),
            svc_username=os.environ.get("AI_SVC_USERNAME"),
            svc_password=os.environ.get("AI_SVC_PASSWORD"),
            maa02_run_at=os.environ.get("AI_MAA02_RUN_AT", cls.maa02_run_at),
            maa05_min_calls=_int("AI_MAA05_MIN_CALLS", cls.maa05_min_calls),
            maa05_error_rate=_float("AI_MAA05_ERROR_RATE", cls.maa05_error_rate),
            maa05_p95_ms=_int("AI_MAA05_P95_MS", cls.maa05_p95_ms),
            maa05_min_feedback=_int("AI_MAA05_MIN_FEEDBACK", cls.maa05_min_feedback),
            maa05_reject_rate=_float("AI_MAA05_REJECT_RATE", cls.maa05_reject_rate),
        )
