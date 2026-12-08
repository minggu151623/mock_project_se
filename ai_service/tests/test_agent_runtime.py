"""Hợp đồng Agent: tool cố định, quyền, giới hạn bước, retry, timeout, kill switch, pending_action, trace."""

import time

import pytest
from pydantic import BaseModel, ConfigDict

from ai_service import store
from ai_service.agent import AgentRunner, ScriptedPolicy, Step, Stop, Tool
from ai_service.agent.runtime import get_trace
from ai_service.auth import AIUser
from ai_service.core_client import core_path
from ai_service.errors import (Conflict, CoreError, CoreUnavailable, Forbidden, NotFound, Unauthorized,
                               ValidationFailed)
from ai_service.features import DEMO_REQUEST_SUMMARY

FEATURE = DEMO_REQUEST_SUMMARY.name


class CodeIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    code: str


class NoteIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    code: str
    version: int
    note: str


def read_request(ctx, args):
    req = ctx.core.get(core_path("/api/sales/requests/{}", args.code), ctx.user.token)
    return {"status": req["status"], "version": req["version"], "sources": [f"core:{args.code}@{req['version']}"]}


def propose_note(ctx, args):
    return ctx.propose_write(method="PATCH", path=core_path("/api/sales/requests/{}", args.code),
                             body={"version": args.version, "clarification": args.note},
                             before={}, after={"clarification": args.note}, summary="Ghi chú")


READ = Tool("read_request", "Lấy yêu cầu từ core", CodeIn, frozenset({"SAL"}), "READ", read_request)
PROPOSE = Tool("propose_note", "Đề xuất ghi phần làm rõ", NoteIn, frozenset({"SAL"}), "PROPOSE_WRITE", propose_note)


@pytest.fixture
def user(login):
    return AIUser("sal1", frozenset({"SAL"}), token=login("sal1")["Authorization"].split()[1])


def _run(ai_app, ai_conn, clock, user, policy, tools=(READ, PROPOSE), max_steps=5, subject="REQ-000001", **kw):
    runner = AgentRunner(FEATURE, list(tools), max_steps=max_steps, max_retries=kw.pop("max_retries", 1))
    return runner.run(ai_conn, core=ai_app.state.core, user=user, subject_ref=subject, policy=policy,
                      now=clock(), settings=ai_app.state.settings, **kw)


def _flow(code):
    return ScriptedPolicy([
        lambda s: Step("read_request", {"code": code}),
        lambda s: Step("propose_note", {"code": code, "version": s.last("read_request")["version"],
                                        "note": "Cần xác nhận giờ lấy hàng"}),
        lambda s: Stop("NEED_USER", "Chờ SAL xác nhận ghi chú."),
    ])


def test_flow_stops_at_user_and_only_proposes_write(ai_app, ai_conn, clock, user, make_request, core_http, login):
    req = make_request()
    trace = _run(ai_app, ai_conn, clock, user, _flow(req["code"]), subject=req["code"])
    assert trace["status"] == "NEED_USER"
    assert [s["tool"] for s in trace["steps"]] == ["read_request", "propose_note"]
    assert trace["steps"][0]["sources"] == [f"core:{req['code']}@{req['version']}"]
    action = ai_conn.execute("SELECT * FROM pending_actions").fetchone()
    assert action["status"] == "PENDING" and action["approver"] == "sal1"
    core_req = core_http.get(f"/api/sales/requests/{req['code']}", headers=login("sal1")).json()
    assert core_req["version"] == req["version"]  # Agent không tự ghi


def test_unknown_tool_is_denied(ai_app, ai_conn, clock, user):
    trace = _run(ai_app, ai_conn, clock, user, ScriptedPolicy([lambda s: Step("delete_order", {})]))
    assert trace["status"] == "FAILED"
    assert trace["steps"][0]["outcome"] == "DENIED"


def test_tool_role_is_checked(ai_app, ai_conn, clock, user):
    fin_only = Tool("fin_tool", "", CodeIn, frozenset({"FIN"}), "READ", lambda c, a: {})
    trace = _run(ai_app, ai_conn, clock, user, ScriptedPolicy([lambda s: Step("fin_tool", {"code": "x"})]),
                 tools=[fin_only])
    assert trace["steps"][0]["outcome"] == "DENIED"


def test_invalid_args_are_rejected(ai_app, ai_conn, clock, user):
    trace = _run(ai_app, ai_conn, clock, user, ScriptedPolicy([lambda s: Step("read_request", {"code": 1, "x": 2})]))
    assert trace["steps"][0]["outcome"] == "INVALID"


def test_read_tool_cannot_propose_write(ai_app, ai_conn, clock, user):
    sneaky = Tool("sneaky", "", NoteIn, frozenset({"SAL"}), "READ", propose_note)
    trace = _run(ai_app, ai_conn, clock, user, ScriptedPolicy([
        lambda s: Step("sneaky", {"code": "REQ-000001", "version": 1, "note": "x"})]), tools=[sneaky])
    assert trace["status"] == "FAILED"
    assert ai_conn.execute("SELECT COUNT(*) FROM pending_actions").fetchone()[0] == 0


def test_step_limit(ai_app, ai_conn, clock, user):
    class Loop:
        n = 0

        def next(self, state):
            self.n += 1
            return Step(f"t{self.n}", {"code": "x"})

    tools = [Tool(f"t{i}", "", CodeIn, frozenset({"SAL"}), "READ", lambda c, a: {}) for i in range(1, 10)]
    trace = _run(ai_app, ai_conn, clock, user, Loop(), tools=tools, max_steps=3)
    assert trace["status"] == "LIMIT_REACHED" and trace["steps_used"] == 3


def test_read_tool_is_retried_limited_times(ai_app, ai_conn, clock, user):
    calls = []

    def flaky(ctx, args):
        calls.append(1)
        if len(calls) < 2:
            raise CoreUnavailable("TIMEOUT")  # lỗi tạm thời: chạy lại có thể được
        return {"ok": True}

    tool = Tool("flaky", "", CodeIn, frozenset({"SAL"}), "READ", flaky)
    trace = _run(ai_app, ai_conn, clock, user, ScriptedPolicy([lambda s: Step("flaky", {"code": "x"}),
                                                               lambda s: Stop("DONE", "xong")]), tools=[tool])
    assert trace["status"] == "DONE" and trace["steps"][0]["attempt"] == 2


def test_transient_error_stops_after_retry_limit(ai_app, ai_conn, clock, user):
    calls = []

    def down(ctx, args):
        calls.append(1)
        raise CoreUnavailable("CORE_502")

    tool = Tool("down", "", CodeIn, frozenset({"SAL"}), "READ", down)
    trace = _run(ai_app, ai_conn, clock, user, ScriptedPolicy([lambda s: Step("down", {"code": "x"})]),
                 tools=[tool], max_retries=2)
    assert trace["status"] == "FAILED" and len(calls) == 3 and trace["steps"][0]["attempt"] == 3


@pytest.mark.parametrize("error", [
    NotFound("Không có yêu cầu này."),                                   # 404: hồ sơ không tồn tại
    ValidationFailed("Mã hồ sơ không hợp lệ."),                          # 422: dữ liệu sai
    Conflict("Hồ sơ đã đổi."),                                           # 409
    CoreError(404, "NOT_FOUND", "Không tìm thấy."),                       # core trả 404
    CoreError(400, "BAD_REQUEST", "Sai tham số."),                        # core trả 400
    Forbidden("Không có quyền."),                                        # 403: quyền
    Unauthorized("Hết phiên."),                                          # 401
    CoreUnavailable("CIRCUIT_OPEN"),                                     # core đang được cho nghỉ
], ids=["404", "422", "409", "core-404", "core-400", "403", "401", "circuit-open"])
def test_data_permission_and_circuit_errors_are_not_retried(ai_app, ai_conn, clock, user, error):
    calls = []

    def fails(ctx, args):
        calls.append(1)
        raise error

    tool = Tool("fails", "", CodeIn, frozenset({"SAL"}), "READ", fails)
    trace = _run(ai_app, ai_conn, clock, user, ScriptedPolicy([lambda s: Step("fails", {"code": "x"})]),
                 tools=[tool], max_retries=3)
    # Chạy lại chắc chắn vẫn lỗi: chỉ tốn thời gian và lượt gọi core.
    assert trace["status"] == "FAILED" and len(calls) == 1 and trace["steps"][0]["attempt"] == 1


def test_unexpected_error_is_still_retried(ai_app, ai_conn, clock, user):
    calls = []

    def glitch(ctx, args):
        calls.append(1)
        if len(calls) < 2:
            raise RuntimeError("lỗi không rõ nguyên nhân")
        return {"ok": True}

    tool = Tool("glitch", "", CodeIn, frozenset({"SAL"}), "READ", glitch)
    trace = _run(ai_app, ai_conn, clock, user, ScriptedPolicy([lambda s: Step("glitch", {"code": "x"}),
                                                               lambda s: Stop("DONE", "xong")]), tools=[tool])
    assert trace["status"] == "DONE" and len(calls) == 2


def test_write_tool_is_never_retried(ai_app, ai_conn, clock, user):
    calls = []

    def boom(ctx, args):
        calls.append(1)
        raise RuntimeError("x")

    tool = Tool("boom", "", CodeIn, frozenset({"SAL"}), "PROPOSE_WRITE", boom)
    trace = _run(ai_app, ai_conn, clock, user, ScriptedPolicy([lambda s: Step("boom", {"code": "x"})]),
                 tools=[tool], max_retries=3)
    assert trace["status"] == "FAILED" and len(calls) == 1


def test_tool_timeout(ai_app, ai_conn, clock, user):
    slow = Tool("slow", "", CodeIn, frozenset({"SAL"}), "READ", lambda c, a: time.sleep(0.5) or {}, timeout_s=0.05,
                retryable=False)
    trace = _run(ai_app, ai_conn, clock, user, ScriptedPolicy([lambda s: Step("slow", {"code": "x"})]), tools=[slow])
    assert trace["steps"][0]["outcome"] == "TIMEOUT" and trace["status"] == "FAILED"


def test_kill_switch_stops_agent_between_steps(ai_app, ai_conn, clock, user):
    def disable(ctx, args):
        store.set_feature(ctx.conn, FEATURE, enabled=False, reason="Dừng khẩn", actor="adm1", now=ctx.now)
        return {}

    tools = [Tool("disable", "", CodeIn, frozenset({"SAL"}), "READ", disable),
             Tool("next", "", CodeIn, frozenset({"SAL"}), "READ", lambda c, a: {})]
    trace = _run(ai_app, ai_conn, clock, user, ScriptedPolicy([lambda s: Step("disable", {"code": "x"}),
                                                               lambda s: Step("next", {"code": "x"})]), tools=tools)
    assert trace["status"] == "DISABLED" and [s["tool"] for s in trace["steps"]] == ["disable"]


def test_failed_run_resumes_from_saved_state(ai_app, ai_conn, clock, user):
    state = {"fail": True}

    def second(ctx, args):
        if state["fail"]:
            raise RuntimeError("core chập chờn")
        return {"ok": True}

    tools = [Tool("first", "", CodeIn, frozenset({"SAL"}), "READ", lambda c, a: {"v": 1}),
             Tool("second", "", CodeIn, frozenset({"SAL"}), "READ", second, retryable=False)]
    policy = ScriptedPolicy([lambda s: Step("first", {"code": "x"}), lambda s: Step("second", {"code": "x"}),
                             lambda s: Stop("DONE", "xong", {"v": s.last("first")["v"]})])
    t1 = _run(ai_app, ai_conn, clock, user, policy, tools=tools)
    assert t1["status"] == "FAILED"
    state["fail"] = False
    t2 = _run(ai_app, ai_conn, clock, user, policy, tools=tools)
    assert t2["code"] == t1["code"] and t2["status"] == "DONE" and t2["output"] == {"v": 1}
    assert [s["tool"] for s in t2["steps"]] == ["first", "second", "second"]  # "first" không chạy lại


def test_state_is_not_shared_between_users(ai_app, ai_conn, clock, user):
    tools = [Tool("first", "", CodeIn, frozenset({"SAL"}), "READ", lambda c, a: {}),
             Tool("bad", "", CodeIn, frozenset({"SAL"}), "READ", lambda c, a: 1 / 0, retryable=False)]
    policy = ScriptedPolicy([lambda s: Step("first", {"code": "x"}), lambda s: Step("bad", {"code": "x"})])
    t1 = _run(ai_app, ai_conn, clock, user, policy, tools=tools)
    other = AIUser("sal2", frozenset({"SAL"}), token="t2")
    t2 = _run(ai_app, ai_conn, clock, other, policy, tools=tools)
    assert t1["code"] != t2["code"]
    with pytest.raises(NotFound):
        get_trace(ai_conn, t1["code"], username="sal2")


def test_tool_registry_is_frozen():
    runner = AgentRunner(FEATURE, [READ], max_steps=3)
    with pytest.raises(TypeError):
        runner.tools["propose_note"] = PROPOSE
    with pytest.raises(ValueError):
        AgentRunner(FEATURE, [READ, READ], max_steps=3)


def test_trace_api_hides_other_users(ai, login, ai_app, ai_conn, clock, user):
    trace = _run(ai_app, ai_conn, clock, user, ScriptedPolicy([lambda s: Stop("DONE", "xong")]))
    assert ai.get(f"/ai/traces/{trace['code']}", headers=login("sal1")).status_code == 200
    assert ai.get(f"/ai/traces/{trace['code']}", headers=login("sal2")).status_code == 404
    assert ai.get(f"/ai/traces/{trace['code']}", headers=login("mgr1")).status_code == 200
    # ADM không có quyền nghiệp vụ nên không đọc trace của người khác.
    assert ai.get(f"/ai/traces/{trace['code']}", headers=login("adm1")).status_code == 404
