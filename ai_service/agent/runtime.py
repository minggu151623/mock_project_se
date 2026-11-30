"""Runtime chung cho các Agent WAA-01→05 (hợp đồng Agent ở mục 5 của tài liệu yêu cầu AI).

Runtime lo phần kiểm soát; mỗi Agent chỉ viết tool và policy chọn bước tiếp theo.
- Danh sách tool cố định khi tạo runner. Policy không thêm được tool mới.
- Mỗi tool có schema đầu vào, vai trò được dùng, tác động (READ hoặc PROPOSE_WRITE), timeout.
- Tool PROPOSE_WRITE chỉ tạo pending_action, không ghi thẳng vào core.
- Giới hạn số bước và số lần thử lại. Tắt tính năng giữa chừng thì dừng ở bước kế tiếp (kill switch).
- State gắn với (tính năng, hồ sơ, người dùng): không trộn dữ liệu của hai người hay hai hồ sơ.
- Mỗi bước ghi trace: tool, đầu vào, kết quả rút gọn, nguồn, lỗi. Không lưu chain-of-thought.
- Tool lỗi thì lưu tiến độ, trace dừng ở FAILED; chạy lại sẽ tiếp tục từ state đã lưu.
"""

from __future__ import annotations

import json
import time
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeout
from dataclasses import dataclass, field
from datetime import datetime
from types import MappingProxyType
from typing import Any, Callable, Literal, Protocol

from pydantic import BaseModel, ValidationError

from .. import pending, store
from ..auth import AIUser
from ..db import next_code, write_tx
from ..errors import AIError, Conflict, NotFound
from ..store import dumps, loads
from ..timeutil import to_db

Effect = Literal["READ", "PROPOSE_WRITE"]


@dataclass(frozen=True)
class Tool:
    name: str
    description: str
    input_model: type[BaseModel]
    roles: frozenset[str]
    effect: Effect
    func: Callable[["ToolContext", BaseModel], dict]
    timeout_s: float = 5.0
    retryable: bool = True  # chỉ thử lại khi tool không gây tác động phụ


@dataclass
class ToolContext:
    conn: Any
    core: Any
    user: AIUser
    now: datetime
    feature: str
    subject_ref: str
    trace_code: str
    settings: Any
    gateway: Any = None
    effect: Effect = "READ"

    def propose_write(self, *, method: str, path: str, body: dict, before: dict, after: dict,
                      summary: str) -> dict:
        if self.effect != "PROPOSE_WRITE":
            raise Conflict("Tool chỉ đọc không được tạo đề xuất ghi.", code="TOOL_EFFECT_VIOLATION")
        return pending.propose(self.conn, feature=self.feature, subject_ref=self.subject_ref, method=method,
                               path=path, body=body, before=before, after=after, summary=summary, user=self.user,
                               ttl_minutes=self.settings.pending_action_ttl_minutes, now=self.now)


@dataclass
class AgentState:
    data: dict = field(default_factory=dict)
    history: list[dict] = field(default_factory=list)

    def last(self, tool: str) -> dict | None:
        for item in reversed(self.history):
            if item["tool"] == tool and item["outcome"] == "OK":
                return item["result"]
        return None


@dataclass(frozen=True)
class Step:
    tool: str
    args: dict


@dataclass(frozen=True)
class Stop:
    status: Literal["DONE", "NEED_USER"]
    reason: str
    output: dict = field(default_factory=dict)


class Policy(Protocol):
    def next(self, state: AgentState) -> Step | Stop: ...


class ScriptedPolicy:
    """Policy theo luồng cố định: mỗi bước là một hàm nhận state và trả Step hoặc Stop.

    Phù hợp với các luồng đã chốt trong yêu cầu (đọc → chuẩn hóa → kiểm tra → … → người dùng review).
    """

    def __init__(self, steps: list[Callable[[AgentState], Step | Stop | None]]):
        self.steps = steps

    def next(self, state: AgentState) -> Step | Stop:
        done = {h["tool"] for h in state.history if h["outcome"] == "OK"}
        for fn in self.steps:
            decision = fn(state)
            if decision is None:
                continue
            if isinstance(decision, Step) and decision.tool in done:
                continue
            return decision
        return Stop("DONE", "Đã chạy hết các bước.")


class AgentRunner:
    def __init__(self, feature: str, tools: list[Tool], *, max_steps: int, max_retries: int = 1):
        names = [t.name for t in tools]
        if len(names) != len(set(names)):
            raise ValueError("Tên tool bị trùng")
        self.feature = feature
        self.tools = MappingProxyType({t.name: t for t in tools})
        self.max_steps = max_steps
        self.max_retries = max_retries

    def run(self, conn, *, core, user: AIUser, subject_ref: str, policy: Policy, now: datetime, settings,
            gateway=None, initial: dict | None = None) -> dict:
        trace_code, state, steps_used = self._open_trace(conn, user, subject_ref, initial, now)
        while True:
            if not store.feature_enabled(conn, self.feature):
                return self._close(conn, trace_code, state, steps_used, "DISABLED",
                                   "Tính năng đã bị tắt. Tiếp tục thủ công.", now)
            if steps_used >= self.max_steps:
                return self._close(conn, trace_code, state, steps_used, "LIMIT_REACHED",
                                   f"Đạt giới hạn {self.max_steps} bước.", now)
            decision = policy.next(state)
            if isinstance(decision, Stop):
                state.data["output"] = decision.output
                return self._close(conn, trace_code, state, steps_used, decision.status, decision.reason, now)

            steps_used += 1
            ok, result = self._run_step(conn, decision, core=core, user=user, subject_ref=subject_ref,
                                        trace_code=trace_code, seq=steps_used, settings=settings,
                                        gateway=gateway, now=now)
            state.history.append({"tool": decision.tool, "outcome": "OK" if ok else "ERROR", "result": result})
            if not ok:
                return self._close(conn, trace_code, state, steps_used, "FAILED",
                                   result.get("message", "Tool lỗi."), now)
            self._save(conn, trace_code, state, steps_used, now)

    # ----- từng bước -----

    def _run_step(self, conn, step: Step, *, core, user, subject_ref, trace_code, seq, settings, gateway, now):
        tool = self.tools.get(step.tool)
        if tool is None:
            return self._record(conn, trace_code, seq, step, "DENIED", {"message": "Tool không có trong danh sách."},
                                1, 0, now)
        if not user.has_any(tool.roles):
            return self._record(conn, trace_code, seq, step, "DENIED",
                                {"message": "Người dùng không có quyền dùng tool này."}, 1, 0, now)
        try:
            args = tool.input_model.model_validate(step.args)
        except ValidationError as exc:
            return self._record(conn, trace_code, seq, step, "INVALID",
                                {"message": "Tham số tool không hợp lệ.", "errors": exc.errors(include_url=False)[:5]},
                                1, 0, now)
        ctx = ToolContext(conn=conn, core=core, user=user, now=now, feature=self.feature, subject_ref=subject_ref,
                          trace_code=trace_code, settings=settings, gateway=gateway, effect=tool.effect)
        attempts = 1 + (self.max_retries if tool.retryable and tool.effect == "READ" else 0)
        outcome, result = "ERROR", {"message": "Tool lỗi."}
        started = time.monotonic()
        for attempt in range(1, attempts + 1):
            outcome, result = _call_with_timeout(tool, ctx, args)
            if outcome == "OK":
                break
        duration = int((time.monotonic() - started) * 1000)
        return self._record(conn, trace_code, seq, step, outcome, result, attempt, duration, now)

    def _record(self, conn, trace_code, seq, step, outcome, result, attempt, duration_ms, now):
        summary = json.dumps(result, ensure_ascii=False, default=str)
        sources = result.get("sources", []) if isinstance(result, dict) else []
        with write_tx(conn):
            conn.execute(
                "INSERT INTO ai_trace_steps(trace_code, seq, tool, args_json, outcome, result_summary, sources_json, "
                "attempt, duration_ms, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (trace_code, seq, step.tool, dumps(step.args), outcome, summary[:1000], dumps(sources), attempt,
                 duration_ms, to_db(now)),
            )
        return outcome == "OK", result

    # ----- trace -----

    def _open_trace(self, conn, user, subject_ref, initial, now):
        with write_tx(conn):
            row = conn.execute(
                "SELECT * FROM ai_traces WHERE feature=? AND subject_ref=? AND username=? "
                "AND status IN ('RUNNING', 'NEED_USER', 'FAILED') ORDER BY id DESC LIMIT 1",
                (self.feature, subject_ref, user.username)).fetchone()
            if row is not None:
                st = loads(row["state_json"])
                conn.execute("UPDATE ai_traces SET status='RUNNING', updated_at=? WHERE code=?",
                             (to_db(now), row["code"]))
                state = AgentState(data=st.get("data", {}), history=st.get("history", []))
                if initial:
                    state.data.update(initial)
                return row["code"], state, row["steps_used"]
            code = next_code(conn, "TRC")
            state = AgentState(data=dict(initial or {}))
            conn.execute(
                "INSERT INTO ai_traces(code, feature, subject_ref, username, status, state_json, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, 'RUNNING', ?, ?, ?)",
                (code, self.feature, subject_ref, user.username, dumps(_state_json(state)), to_db(now), to_db(now)),
            )
        return code, state, 0

    def _save(self, conn, code, state, steps_used, now):
        with write_tx(conn):
            conn.execute("UPDATE ai_traces SET state_json=?, steps_used=?, updated_at=? WHERE code=?",
                         (dumps(_state_json(state)), steps_used, to_db(now), code))

    def _close(self, conn, code, state, steps_used, status, reason, now):
        with write_tx(conn):
            conn.execute(
                "UPDATE ai_traces SET status=?, stop_reason=?, state_json=?, steps_used=?, updated_at=? WHERE code=?",
                (status, reason, dumps(_state_json(state)), steps_used, to_db(now), code))
        return get_trace(conn, code)


def _state_json(state: AgentState) -> dict:
    return {"data": state.data, "history": state.history}


_executor = ThreadPoolExecutor(max_workers=8, thread_name_prefix="ai-tool")


def _call_with_timeout(tool: Tool, ctx: ToolContext, args: BaseModel) -> tuple[str, dict]:
    future = _executor.submit(tool.func, ctx, args)
    try:
        result = future.result(timeout=tool.timeout_s)
    except FutureTimeout:
        return "TIMEOUT", {"message": f"Tool {tool.name} quá {tool.timeout_s} giây."}
    except AIError as exc:
        return "ERROR", {"message": exc.message, "code": exc.code, "details": exc.details}
    except Exception:  # lỗi bất ngờ trong tool không được làm sập Agent
        return "ERROR", {"message": f"Tool {tool.name} gặp lỗi không mong muốn."}
    if not isinstance(result, dict):
        return "ERROR", {"message": f"Tool {tool.name} phải trả dict."}
    return "OK", result


def get_trace(conn, code: str, *, username: str | None = None) -> dict:
    row = conn.execute("SELECT * FROM ai_traces WHERE code = ?", (code,)).fetchone()
    if row is None or (username is not None and row["username"] != username):
        raise NotFound("Không có trace này.", details={"code": code})
    steps = conn.execute("SELECT * FROM ai_trace_steps WHERE trace_code = ? ORDER BY seq", (code,)).fetchall()
    state = loads(row["state_json"])
    return {
        "code": row["code"], "feature": row["feature"], "subject_ref": row["subject_ref"],
        "username": row["username"], "status": row["status"], "stop_reason": row["stop_reason"],
        "steps_used": row["steps_used"], "output": state.get("data", {}).get("output"),
        "created_at": row["created_at"], "updated_at": row["updated_at"],
        "steps": [{"seq": s["seq"], "tool": s["tool"], "args": loads(s["args_json"]), "outcome": s["outcome"],
                   "result_summary": s["result_summary"], "sources": loads(s["sources_json"]),
                   "attempt": s["attempt"], "duration_ms": s["duration_ms"], "created_at": s["created_at"]}
                  for s in steps],
    }
