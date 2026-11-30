"""Client gọi core API. Đây là đường duy nhất để dịch vụ AI đọc hoặc ghi dữ liệu nghiệp vụ.

- Luôn gọi bằng token của người dùng (hoặc của tài khoản dịch vụ cho job nền), để core tự kiểm quyền.
- Đọc: timeout ngắn, retry giới hạn khi lỗi mạng hoặc core 5xx.
- Ghi: chỉ các endpoint trong WRITE_ALLOWLIST, không tự retry. Gọi qua pending_action.
- Circuit breaker: core lỗi liên tục thì ngừng gọi một lúc và trả thông báo fallback.
"""

from __future__ import annotations

import re
import threading
import time
from dataclasses import dataclass, field
from typing import Any, Callable
from urllib.parse import quote

import httpx

from .errors import CoreError, CoreUnavailable, Unauthorized, ValidationFailed, WriteNotAllowed

# ---------- Danh sách ghi cho phép ----------


@dataclass(frozen=True)
class WriteRule:
    method: str
    pattern: re.Pattern
    purpose: str
    allowed_fields: frozenset[str]
    required_fields: frozenset[str] = frozenset()
    field_values: dict[str, frozenset] = field(default_factory=dict)
    # True khi gửi lại cùng request không gây ghi hai lần (core kiểm version hoặc Idempotency-Key).
    retry_safe: bool = False


WRITE_ALLOWLIST: tuple[WriteRule, ...] = (
    WriteRule(
        method="POST",
        pattern=re.compile(r"^/api/sales/requests$"),
        purpose="Tạo yêu cầu nội bộ từ bản trích xuất đã được SAL sửa và xác nhận (SRI-04, WAA-01)",
        allowed_fields=frozenset({"service_type", "contact", "service_data"}),
        required_fields=frozenset({"service_type", "contact", "service_data"}),
        # Core chưa dùng Idempotency-Key cho endpoint này. Gửi lại có thể tạo hai yêu cầu,
        # nên timeout ở bước này được ghi là OUTCOME_UNKNOWN, người dùng tự kiểm.
        retry_safe=False,
    ),
    WriteRule(
        method="PATCH",
        pattern=re.compile(r"^/api/sales/requests/REQ-\d{6}$"),
        purpose="Ghi câu hỏi làm rõ hoặc tóm tắt bàn giao vào yêu cầu (SRI-05)",
        allowed_fields=frozenset({"version", "clarification", "status"}),
        required_fields=frozenset({"version"}),
        field_values={"status": frozenset({"CLARIFYING"})},
        retry_safe=True,  # core kiểm version: gửi lại sẽ nhận VERSION_CONFLICT, không ghi hai lần
    ),
)


def check_write(method: str, path: str, body: Any) -> WriteRule:
    """Ném WriteNotAllowed nếu thao tác ghi không nằm trong danh sách cho phép."""
    method = method.upper()
    rule = next((r for r in WRITE_ALLOWLIST if r.method == method and r.pattern.match(path)), None)
    if rule is None:
        raise WriteNotAllowed(
            "Dịch vụ AI không được phép thực hiện thao tác này. Hãy làm trên cổng nội bộ.",
            details={"method": method, "path": path},
        )
    if not isinstance(body, dict):
        raise WriteNotAllowed("Dữ liệu ghi không hợp lệ.", details={"path": path})
    extra = set(body) - rule.allowed_fields
    missing = rule.required_fields - set(body)
    if extra or missing:
        raise WriteNotAllowed(
            "Dịch vụ AI chỉ được ghi một số trường của thao tác này.",
            details={"path": path, "fields_not_allowed": sorted(extra), "fields_missing": sorted(missing)},
        )
    for name, allowed in rule.field_values.items():
        if name in body and body[name] not in allowed:
            raise WriteNotAllowed(
                "Giá trị này AI không được phép ghi.",
                details={"path": path, "field": name, "allowed": sorted(allowed)},
            )
    return rule


def core_path(template: str, *parts: str) -> str:
    """Ghép đường dẫn core an toàn: mỗi phần được mã hóa, không chèn được '/' hay '..'."""
    for p in parts:
        if not isinstance(p, str) or not p or len(p) > 100:
            raise ValidationFailed("Mã hồ sơ không hợp lệ.", details={"value": str(p)[:100]})
    return template.format(*(quote(p, safe="") for p in parts))


# ---------- Circuit breaker ----------


class CircuitBreaker:
    def __init__(self, threshold: int, cooldown_s: float, clock: Callable[[], float] = time.monotonic):
        self.threshold = threshold
        self.cooldown_s = cooldown_s
        self._clock = clock
        self._lock = threading.Lock()
        self._failures = 0
        self._opened_at: float | None = None

    @property
    def state(self) -> str:
        with self._lock:
            return self._state_locked()

    def _state_locked(self) -> str:
        if self._opened_at is None:
            return "CLOSED"
        if self._clock() - self._opened_at >= self.cooldown_s:
            return "HALF_OPEN"
        return "OPEN"

    def before_call(self) -> None:
        with self._lock:
            if self._state_locked() == "OPEN":
                raise CoreUnavailable("CIRCUIT_OPEN")

    def success(self) -> None:
        with self._lock:
            self._failures = 0
            self._opened_at = None

    def failure(self) -> None:
        with self._lock:
            self._failures += 1
            half_open = self._state_locked() == "HALF_OPEN"
            if half_open or self._failures >= self.threshold:
                self._opened_at = self._clock()


# ---------- Client ----------


@dataclass
class CoreResponse:
    status_code: int
    data: Any


class CoreClient:
    def __init__(self, http: httpx.Client, *, read_retries: int = 2, breaker: CircuitBreaker | None = None,
                 sleep: Callable[[float], None] = time.sleep):
        self.http = http
        self.read_retries = read_retries
        self.breaker = breaker or CircuitBreaker(5, 30.0)
        self._sleep = sleep

    @classmethod
    def from_settings(cls, settings) -> "CoreClient":
        http = httpx.Client(base_url=settings.core_base_url, timeout=settings.core_timeout_s,
                            headers={"User-Agent": "mock-ai-service"})
        return cls(http, read_retries=settings.core_read_retries,
                   breaker=CircuitBreaker(settings.breaker_failure_threshold, settings.breaker_cooldown_s))

    # --- đọc ---

    def me(self, token: str) -> dict:
        return self.get("/api/auth/me", token)

    def get(self, path: str, token: str, params: dict | None = None) -> Any:
        self._check_path(path)
        attempts = self.read_retries + 1
        for attempt in range(attempts):
            try:
                resp = self._send("GET", path, token, params=params)
            except CoreUnavailable:
                if attempt + 1 >= attempts or self.breaker.state == "OPEN":
                    raise
                self._sleep(0.2 * (2 ** attempt))
                continue
            return self._parse(resp).data
        raise CoreUnavailable("RETRY_EXHAUSTED")  # pragma: no cover

    # --- ghi (chỉ pending_action gọi) ---

    def write(self, method: str, path: str, token: str, body: dict, *, idempotency_key: str) -> CoreResponse:
        self._check_path(path)
        check_write(method, path, body)
        resp = self._send(method.upper(), path, token, json=body,
                          headers={"Idempotency-Key": idempotency_key})
        return self._parse(resp)

    # --- đăng nhập tài khoản dịch vụ ---

    def login(self, username: str, password: str) -> dict:
        resp = self._send("POST", "/api/auth/login", None, json={"username": username, "password": password})
        return self._parse(resp).data

    # --- nội bộ ---

    @staticmethod
    def _check_path(path: str) -> None:
        if not path.startswith("/api/") or ".." in path or "//" in path or "://" in path:
            raise ValidationFailed("Đường dẫn core không hợp lệ.", details={"path": path[:200]})

    def _send(self, method: str, path: str, token: str | None, *, params=None, json=None,
              headers: dict | None = None) -> httpx.Response:
        self.breaker.before_call()
        h = dict(headers or {})
        if token:
            h["Authorization"] = f"Bearer {token}"
        try:
            resp = self.http.request(method, path, params=params, json=json, headers=h)
        except httpx.TimeoutException:
            self.breaker.failure()
            raise CoreUnavailable("TIMEOUT")
        except httpx.TransportError:
            self.breaker.failure()
            raise CoreUnavailable("CONNECTION_ERROR")
        if resp.status_code >= 500:
            self.breaker.failure()
            raise CoreUnavailable(f"CORE_{resp.status_code}")
        self.breaker.success()
        return resp

    @staticmethod
    def _parse(resp: httpx.Response) -> CoreResponse:
        ctype = resp.headers.get("content-type", "")
        data: Any = resp.json() if "application/json" in ctype else resp.content
        if resp.status_code < 400:
            return CoreResponse(resp.status_code, data)
        err = (data or {}).get("error", {}) if isinstance(data, dict) else {}
        code = err.get("code") or f"CORE_{resp.status_code}"
        message = err.get("message") or "Hệ thống nghiệp vụ từ chối yêu cầu."
        if resp.status_code == 401:
            raise Unauthorized(message, code=code)
        raise CoreError(resp.status_code, code, message, err.get("details"))
