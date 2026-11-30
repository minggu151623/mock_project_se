"""Lỗi của dịch vụ AI. Cùng dạng JSON với core: {"error": {"code", "message", "details"}}."""

from __future__ import annotations

FALLBACK_MESSAGE = "Tính năng AI tạm thời không dùng được. Bạn vẫn tiếp tục thao tác thủ công trên cổng nội bộ."


class AIError(Exception):
    status_code = 400
    code = "AI_ERROR"

    def __init__(self, message: str, *, code: str | None = None, details: dict | None = None,
                 status_code: int | None = None):
        super().__init__(message)
        self.message = message
        if code:
            self.code = code
        if status_code:
            self.status_code = status_code
        self.details = details or {}


class Unauthorized(AIError):
    status_code = 401
    code = "UNAUTHORIZED"


class Forbidden(AIError):
    status_code = 403
    code = "FORBIDDEN"


class NotFound(AIError):
    status_code = 404
    code = "NOT_FOUND"


class ValidationFailed(AIError):
    status_code = 422
    code = "VALIDATION_ERROR"


class Conflict(AIError):
    status_code = 409
    code = "CONFLICT"


class FeatureDisabled(AIError):
    status_code = 503
    code = "AI_FEATURE_DISABLED"

    def __init__(self, feature: str):
        super().__init__(FALLBACK_MESSAGE, details={"feature": feature, "fallback": "MANUAL"})


class LimitExceeded(AIError):
    status_code = 429
    code = "AI_LIMIT_EXCEEDED"


class AIUnavailable(AIError):
    """Model hoặc pipeline lỗi. Không chặn quy trình thủ công (AI-NFR-02)."""

    status_code = 503
    code = "AI_UNAVAILABLE"

    def __init__(self, reason: str, *, details: dict | None = None):
        super().__init__(FALLBACK_MESSAGE, details={"reason": reason, "fallback": "MANUAL", **(details or {})})


class CoreUnavailable(AIError):
    """Không gọi được core (timeout, lỗi mạng, core 5xx hoặc circuit breaker đang mở)."""

    status_code = 503
    code = "CORE_UNAVAILABLE"

    def __init__(self, reason: str):
        super().__init__("Không kết nối được hệ thống nghiệp vụ. Thử lại sau ít phút.",
                         details={"reason": reason, "fallback": "MANUAL"})


class CoreError(AIError):
    """Core trả lỗi nghiệp vụ (4xx). Giữ nguyên code và message của core để người dùng hiểu."""

    def __init__(self, status_code: int, code: str, message: str, details: dict | None = None):
        super().__init__(message, code=code, details={"source": "core", **(details or {})},
                         status_code=status_code)


class WriteNotAllowed(AIError):
    status_code = 403
    code = "AI_WRITE_NOT_ALLOWED"
