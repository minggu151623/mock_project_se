"""Timeout, retry giới hạn và circuit breaker khi gọi core."""

import httpx
import pytest

from ai_service.core_client import CircuitBreaker, CoreClient
from ai_service.errors import CoreError, CoreUnavailable, Unauthorized


class Clock:
    t = 0.0

    def __call__(self):
        return self.t


def _client(handler, *, threshold=3, clock=None, retries=2):
    http = httpx.Client(base_url="http://core.test", transport=httpx.MockTransport(handler))
    breaker = CircuitBreaker(threshold, 30.0, clock=clock or Clock())
    return CoreClient(http, read_retries=retries, breaker=breaker, sleep=lambda s: None)


def test_get_retries_on_5xx_then_succeeds():
    calls = []

    def handler(request):
        calls.append(1)
        if len(calls) < 3:
            return httpx.Response(503)
        return httpx.Response(200, json={"ok": True})

    assert _client(handler, threshold=10).get("/api/x", "t") == {"ok": True}
    assert len(calls) == 3


def test_get_gives_up_after_limited_retries():
    calls = []

    def handler(request):
        calls.append(1)
        raise httpx.ConnectTimeout("slow")

    with pytest.raises(CoreUnavailable) as exc:
        _client(handler, threshold=10, retries=2).get("/api/x", "t")
    assert len(calls) == 3
    assert exc.value.details == {"reason": "TIMEOUT", "fallback": "MANUAL"}


def test_breaker_opens_and_stops_calling_core_then_recovers():
    clock = Clock()
    state = {"fail": True, "calls": 0}

    def handler(request):
        state["calls"] += 1
        return httpx.Response(500) if state["fail"] else httpx.Response(200, json={})

    client = _client(handler, threshold=3, clock=clock, retries=0)
    for _ in range(3):
        with pytest.raises(CoreUnavailable):
            client.get("/api/x", "t")
    assert client.breaker.state == "OPEN"
    with pytest.raises(CoreUnavailable) as exc:
        client.get("/api/x", "t")
    assert exc.value.details["reason"] == "CIRCUIT_OPEN"
    assert state["calls"] == 3  # không gọi core khi breaker mở

    clock.t = 31
    state["fail"] = False
    assert client.breaker.state == "HALF_OPEN"
    client.get("/api/x", "t")
    assert client.breaker.state == "CLOSED"


def test_half_open_failure_reopens_immediately():
    clock = Clock()

    def handler(request):
        return httpx.Response(500)

    client = _client(handler, threshold=2, clock=clock, retries=0)
    for _ in range(2):
        with pytest.raises(CoreUnavailable):
            client.get("/api/x", "t")
    clock.t = 31
    with pytest.raises(CoreUnavailable):
        client.get("/api/x", "t")
    assert client.breaker.state == "OPEN"


def test_write_is_not_retried():
    calls = []

    def handler(request):
        calls.append(request)
        return httpx.Response(503)

    with pytest.raises(CoreUnavailable):
        _client(handler, threshold=10).write("PATCH", "/api/sales/requests/REQ-000001", "t",
                                             {"version": 1, "clarification": "x"}, idempotency_key="PA-000001")
    assert len(calls) == 1
    assert calls[0].headers["Idempotency-Key"] == "PA-000001"
    assert calls[0].headers["Authorization"] == "Bearer t"


def test_core_4xx_keeps_code_and_does_not_trip_breaker():
    def handler(request):
        return httpx.Response(409, json={"error": {"code": "VERSION_CONFLICT", "message": "Lệch phiên bản",
                                                   "details": {"current": 2}}})

    client = _client(handler, threshold=1)
    with pytest.raises(CoreError) as exc:
        client.get("/api/x", "t")
    assert exc.value.code == "VERSION_CONFLICT" and exc.value.status_code == 409
    assert exc.value.details == {"source": "core", "current": 2}
    assert client.breaker.state == "CLOSED"


def test_core_401_becomes_unauthorized():
    def handler(request):
        return httpx.Response(401, json={"error": {"code": "SESSION_EXPIRED", "message": "Hết phiên"}})

    with pytest.raises(Unauthorized) as exc:
        _client(handler).get("/api/auth/me", "t")
    assert exc.value.code == "SESSION_EXPIRED"
