"""Job nền không chạy trùng; tài khoản dịch vụ tự đăng nhập lại khi hết phiên."""

import httpx
import pytest

from ai_service import jobs, pending
from ai_service.auth import AIUser
from ai_service.batch import ServiceSession
from ai_service.core_client import CircuitBreaker, CoreClient
from ai_service.errors import Conflict, Unauthorized


def test_same_job_key_is_not_queued_twice(ai_conn, clock):
    j1, created1 = jobs.enqueue(ai_conn, kind="forecast", job_key="2026-12-01", payload={}, created_by="u",
                                now=clock())
    j2, created2 = jobs.enqueue(ai_conn, kind="forecast", job_key="2026-12-01", payload={}, created_by="u",
                                now=clock())
    assert created1 and not created2 and j1["code"] == j2["code"]
    jobs.run_next(ai_conn, {"forecast": lambda p: {"ok": 1}}, now=clock())
    _, created3 = jobs.enqueue(ai_conn, kind="forecast", job_key="2026-12-01", payload={}, created_by="u",
                               now=clock())
    assert created3  # job cũ đã xong thì chạy lại được


def test_failed_job_retries_then_stops(ai_conn, clock):
    job, _ = jobs.enqueue(ai_conn, kind="k", job_key="x", payload={}, created_by="u", now=clock(), max_attempts=2)

    def boom(payload):
        raise RuntimeError("lỗi model")

    assert jobs.run_next(ai_conn, {"k": boom}, now=clock())["status"] == "QUEUED"
    last = jobs.run_next(ai_conn, {"k": boom}, now=clock())
    assert last["status"] == "FAILED" and last["attempts"] == 2 and "lỗi model" in last["error"]
    assert jobs.run_next(ai_conn, {"k": boom}, now=clock()) is None


def test_service_session_logs_in_again_on_401(core):
    session = ServiceSession(core, "mgr1", "Password@123")
    first = session.user()
    assert first.username == "mgr1" and "MGR" in first.roles
    seen = []

    def call(u: AIUser):
        seen.append(u.token)
        if len(seen) == 1:
            raise Unauthorized("Hết phiên")
        return "ok"

    assert session.call(call) == "ok"
    assert seen[0] != seen[1]


def test_service_session_requires_credentials(core):
    with pytest.raises(RuntimeError):
        ServiceSession(core, None, None)


def test_timeout_on_create_request_marks_outcome_unknown(ai_conn, clock):
    """POST tạo yêu cầu chưa có Idempotency-Key ở core: timeout thì không tự làm lại."""

    def handler(request):
        raise httpx.ReadTimeout("chậm")

    http = httpx.Client(base_url="http://core.test", transport=httpx.MockTransport(handler))
    core = CoreClient(http, read_retries=0, breaker=CircuitBreaker(10, 30), sleep=lambda s: None)
    user = AIUser("sal1", frozenset({"SAL"}), token="t")
    body = {"service_type": "TRANSPORT", "contact": {}, "service_data": {}}
    action = pending.propose(ai_conn, feature="demo_request_summary", subject_ref="NEW", method="POST",
                             path="/api/sales/requests", body=body, before={}, after=body, summary="Tạo yêu cầu",
                             user=user, ttl_minutes=30, now=clock())
    with pytest.raises(Conflict) as exc:
        pending.confirm(ai_conn, core, action["code"], user=user, now=clock())
    assert exc.value.code == "OUTCOME_UNKNOWN"
    assert pending.get(ai_conn, action["code"])["status"] == "OUTCOME_UNKNOWN"
    with pytest.raises(Conflict):
        pending.confirm(ai_conn, core, action["code"], user=user, now=clock())


def test_connection_error_before_send_can_be_retried(ai_conn, clock):
    state = {"down": True}

    def handler(request):
        if state["down"]:
            raise httpx.ConnectError("không kết nối")
        return httpx.Response(200, json={"code": "REQ-000001", "version": 2})

    http = httpx.Client(base_url="http://core.test", transport=httpx.MockTransport(handler))
    core = CoreClient(http, read_retries=0, breaker=CircuitBreaker(10, 30), sleep=lambda s: None)
    user = AIUser("sal1", frozenset({"SAL"}), token="t")
    action = pending.propose(ai_conn, feature="demo_request_summary", subject_ref="REQ-000001", method="PATCH",
                             path="/api/sales/requests/REQ-000001", body={"version": 1, "clarification": "x"},
                             before={}, after={}, summary="Ghi", user=user, ttl_minutes=30, now=clock())
    with pytest.raises(Exception):
        pending.confirm(ai_conn, core, action["code"], user=user, now=clock())
    assert pending.get(ai_conn, action["code"])["status"] == "FAILED"
    state["down"] = False
    assert pending.confirm(ai_conn, core, action["code"], user=user, now=clock())["status"] == "EXECUTED"
