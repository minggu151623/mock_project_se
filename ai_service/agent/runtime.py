"""Runtime chung cho các Agent WAA-01→05 (hợp đồng Agent ở mục 5 của tài liệu yêu cầu AI).

Runtime lo phần kiểm soát; mỗi Agent chỉ viết tool và policy chọn bước tiếp theo.
- Danh sách tool cố định khi tạo runner. Policy không thêm được tool mới.
- Mỗi tool có schema đầu vào, vai trò được dùng, tác động (READ hoặc PROPOSE_WRITE), timeout.
- Tool PROPOSE_WRITE chỉ tạo pending_action, không ghi thẳng vào core.
- Giới hạn số bước và số lần thử lại. Chỉ chạy lại ngay khi lỗi có thể tự hết (hết thời gian, mất kết nối, 5xx,
  lỗi chưa rõ); lỗi dữ liệu (400/404/409/422), quyền hoặc circuit đang mở thì không chạy lại.
  Tắt tính năng giữa chừng thì dừng ở bước kế tiếp (kill switch).
- State gắn với (tính năng, hồ sơ, người dùng): không trộn dữ liệu của hai người hay hai hồ sơ.
- Mỗi bước ghi trace: tool, đầu vào, kết quả rút gọn, nguồn, lỗi. Không lưu chain-of-thought.
- Tool lỗi thì lưu tiến độ, trace dừng ở FAILED; chạy lại sẽ tiếp tục từ state đã lưu.
- Có `recovery` (xem recovery.py) thì trước khi dừng, chọn cách phục hồi trong danh sách code cho phép:
  thử lại, bỏ qua bước không bắt buộc, hỏi người dùng hoặc dừng. Mỗi lựa chọn được ghi vào trace.
- Mỗi bước ghi số lần gọi model (`llm`): bước nào Gemini làm, bước nào chỉ chạy code/rule, gọi lỗi thì lý do.
  Đếm bằng cách quan sát LLMGateway trong lúc tool chạy, nên đúng cả khi tool gọi model gián tiếp qua tool khác.
- Có `on_event` thì runtime báo từng sự kiện (bắt đầu, bước bắt đầu, bước xong, phục hồi, kết thúc) để màn hình
  hiện tiến trình trực tiếp. Sự kiện chỉ có tên tool, mô tả tool, kết quả, thời gian và lý do phục hồi đã ghi
  trong trace; không có đầu vào của người dùng hay chain-of-thought. Hàm nhận sự kiện lỗi không làm hỏng Agent.
"""

from __future__ import annotations

import json
import logging
import threading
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
from ..llm import observe_calls
from ..store import dumps, loads
from ..timeutil import to_db
from .recovery import Advisor, Decision, Failure, allowed_actions, classify, rule_choice, worth_retrying

Effect = Literal["READ", "PROPOSE_WRITE"]
log = logging.getLogger(__name__)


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
    required: bool = True  # False: khi lỗi, phục hồi được phép bỏ qua bước này và ghi rõ phần thiếu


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
        done = {h["tool"] for h in state.history if h["outcome"] in ("OK", "SKIPPED")}
        for fn in self.steps:
            decision = fn(state)
            if decision is None:
                continue
            if isinstance(decision, Step) and decision.tool in done:
                continue
            return decision
        return Stop("DONE", "Đã chạy hết các bước.")


class AgentRunner:
    def __init__(self, feature: str, tools: list[Tool], *, max_steps: int, max_retries: int = 1,
                 recovery: Advisor | None = None, max_recoveries: int = 2, retry_backoff_s: float = 0.5):
        names = [t.name for t in tools]
        if len(names) != len(set(names)):
            raise ValueError("Tên tool bị trùng")
        self.feature = feature
        self.tools = MappingProxyType({t.name: t for t in tools})
        self.max_steps = max_steps
        self.max_retries = max_retries
        self.recovery = recovery
        self.max_recoveries = max_recoveries
        self.retry_backoff_s = retry_backoff_s

    def run(self, conn, *, core, user: AIUser, subject_ref: str, policy: Policy, now: datetime, settings,
            gateway=None, initial: dict | None = None, on_event: Callable[[dict], None] | None = None) -> dict:
        emit = _emitter(on_event)
        trace_code, state, steps_used = self._open_trace(conn, user, subject_ref, initial, now)
        # order_by: ai chọn bước tiếp theo. CODE = luồng cố định, LLM = model chọn trong các bước code cho phép.
        order_by = getattr(policy, "order_by", "CODE" if isinstance(policy, ScriptedPolicy) else "POLICY")
        emit({"type": "start", "trace_code": trace_code, "feature": self.feature, "steps_done": steps_used,
              "max_steps": self.max_steps, "order_by": order_by})
        while True:
            if not store.feature_enabled(conn, self.feature):
                return self._close(conn, trace_code, state, steps_used, "DISABLED",
                                   "Tính năng đã bị tắt. Tiếp tục thủ công.", now, emit)
            if steps_used >= self.max_steps:
                return self._close(conn, trace_code, state, steps_used, "LIMIT_REACHED",
                                   f"Đạt giới hạn {self.max_steps} bước.", now, emit)
            with observe_calls(_LLMRecorder(steps_used + 1, "decision", emit)):  # policy có thể hỏi model
                decision = policy.next(state)
            chosen = getattr(policy, "last_decision", None)
            if chosen:
                emit({"type": "decision", "seq": steps_used + 1, **chosen})
            if isinstance(decision, Stop):
                state.data["output"] = decision.output
                return self._close(conn, trace_code, state, steps_used, decision.status, decision.reason, now, emit)

            steps_used += 1
            tool = self.tools.get(decision.tool)
            emit({"type": "step_start", "seq": steps_used, "tool": decision.tool,
                  "label": tool.description if tool else decision.tool})
            ok, result, outcome, meta = self._run_step(conn, decision, core=core, user=user, subject_ref=subject_ref,
                                                       trace_code=trace_code, seq=steps_used, settings=settings,
                                                       gateway=gateway, now=now, emit=emit)
            emit({"type": "step_end", "seq": steps_used, "tool": decision.tool, "outcome": outcome, **meta,
                  "message": None if ok else result.get("message", "Tool lỗi.")})
            state.history.append({"tool": decision.tool, "outcome": "OK" if ok else "ERROR", "result": result})
            if not ok:
                message = result.get("message", "Tool lỗi.")
                choice = self._recover(conn, trace_code, state, decision, result, outcome, steps_used, user, now,
                                       emit)
                if choice is None or choice.action == "STOP":
                    return self._close(conn, trace_code, state, steps_used, "FAILED", message, now, emit)
                if choice.action == "ASK_USER":
                    return self._close(conn, trace_code, state, steps_used, "FAILED", choice.question, now, emit)
                if choice.action == "SKIP":
                    state.history.append({"tool": decision.tool, "outcome": "SKIPPED",
                                          "result": {"reason": choice.reason}})
                    state.data.setdefault("skipped", []).append({"tool": decision.tool, "reason": choice.reason})
                elif self.retry_backoff_s:  # RETRY: vòng lặp gọi lại policy, bước chưa xong nên chạy lại
                    time.sleep(self.retry_backoff_s)
            self._save(conn, trace_code, state, steps_used, now)

    # ----- phục hồi khi lỗi -----

    def _recover(self, conn, trace_code, state, step: Step, result: dict, outcome: str, seq: int, user, now,
                 emit: Callable[[dict], None] = lambda event: None):
        if self.recovery is None:
            return None
        tool = self.tools.get(step.tool)
        rec = state.data.setdefault("recovery", {"count": 0, "retried": []})
        details = result.get("details") or {}
        failure = Failure(
            tool=step.tool, description=tool.description if tool else step.tool,
            effect=tool.effect if tool else "READ", required=tool.required if tool else True,
            retryable=tool.retryable if tool else False, outcome=outcome, error_code=result.get("code"),
            status=result.get("status"), reason=details.get("reason"),
            already_retried=step.tool in rec["retried"],
            completed=tuple(h["tool"] for h in state.history if h["outcome"] in ("OK", "SKIPPED")))
        allowed = allowed_actions(failure) if tool else ("STOP",)
        if rec["count"] >= self.max_recoveries:
            choice = Decision("STOP", f"Đã phục hồi {rec['count']} lần, không thử thêm.", "RULE", allowed)
        else:
            emit({"type": "recovery_start", "seq": seq, "tool": step.tool, "allowed": list(allowed)})
            with observe_calls(_LLMRecorder(seq, "recovery", emit)):  # advisor có thể hỏi model
                choice = self.recovery.decide(conn, failure, allowed, user=user, now=now)
            if choice.action not in allowed:  # chặn cuối: advisor nào cũng không vượt được danh sách cho phép
                choice = rule_choice(failure, allowed, "FALLBACK", f"{choice.action} không được phép.")
        if choice.action != "STOP":
            rec["count"] += 1
        if choice.action == "RETRY":
            rec["retried"].append(step.tool)
        with write_tx(conn):
            conn.execute(
                "INSERT INTO ai_trace_recoveries(trace_code, seq, tool, outcome, error_code, allowed_json, action, "
                "decided_by, reason, question, prompt_version, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (trace_code, seq, step.tool, outcome, failure.error_code, dumps(list(allowed)), choice.action,
                 choice.decided_by, choice.reason, choice.question, choice.prompt_version, to_db(now)))
        emit({"type": "recovery", "seq": seq, "tool": step.tool, "allowed": list(allowed), "action": choice.action,
              "decided_by": choice.decided_by, "reason": choice.reason})
        return choice

    # ----- từng bước -----

    def _run_step(self, conn, step: Step, *, core, user, subject_ref, trace_code, seq, settings, gateway, now,
                  emit: Callable[[dict], None] = lambda event: None):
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
        recorder = _LLMRecorder(seq, "step", emit)
        started = time.monotonic()
        for attempt in range(1, attempts + 1):
            outcome, result = _call_with_timeout(tool, ctx, args, recorder)
            if outcome == "OK" or not worth_retrying(_kind(outcome, result)):
                break
        duration = int((time.monotonic() - started) * 1000)
        return self._record(conn, trace_code, seq, step, outcome, result, attempt, duration, now,
                            llm=recorder.close())

    def _record(self, conn, trace_code, seq, step, outcome, result, attempt, duration_ms, now, llm=None):
        summary = json.dumps(result, ensure_ascii=False, default=str)
        sources = result.get("sources", []) if isinstance(result, dict) else []
        with write_tx(conn):
            conn.execute(
                "INSERT INTO ai_trace_steps(trace_code, seq, tool, args_json, outcome, result_summary, sources_json, "
                "attempt, duration_ms, created_at, llm_json) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (trace_code, seq, step.tool, dumps(step.args), outcome, summary[:1000], dumps(sources), attempt,
                 duration_ms, to_db(now), dumps(llm) if llm is not None else None),
            )
        return outcome == "OK", result, outcome, {"attempt": attempt, "duration_ms": duration_ms, "llm": llm}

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

    def _close(self, conn, code, state, steps_used, status, reason, now, emit=None):
        with write_tx(conn):
            conn.execute(
                "UPDATE ai_traces SET status=?, stop_reason=?, state_json=?, steps_used=?, updated_at=? WHERE code=?",
                (status, reason, dumps(_state_json(state)), steps_used, to_db(now), code))
        if emit:
            emit({"type": "end", "trace_code": code, "status": status, "stop_reason": reason,
                  "steps_used": steps_used})
        return get_trace(conn, code)


def _emitter(on_event: Callable[[dict], None] | None) -> Callable[[dict], None]:
    """Bọc hàm nhận sự kiện: màn hình đóng giữa chừng hay hàm lỗi thì Agent vẫn chạy tiếp và lưu trace."""
    def emit(event: dict) -> None:
        if on_event is None:
            return
        try:
            on_event(event)
        except Exception:
            log.warning("Bỏ qua lỗi khi báo sự kiện Agent %s", event.get("type"), exc_info=True)
    return emit


def _state_json(state: AgentState) -> dict:
    return {"data": state.data, "history": state.history}


class _LLMRecorder:
    """Đếm lời gọi model trong một bước (hoặc một lần chọn cách phục hồi) và báo sự kiện llm_start / llm_end."""

    def __init__(self, seq: int, purpose: str, emit: Callable[[dict], None]):
        self.seq, self.purpose, self.emit = seq, purpose, emit
        self.calls: list[dict] = []
        self.closed = False
        self._lock = threading.Lock()

    def __call__(self, event: dict) -> None:
        with self._lock:
            if self.closed:  # tool quá giờ vẫn chạy nền: không ghi thêm vào bước đã đóng
                return
            if event["phase"] == "end":
                self.calls.append({k: event.get(k) for k in ("provider", "model", "ok", "reason", "ms")})
        self.emit({"type": f"llm_{event['phase']}", "seq": self.seq, "purpose": self.purpose,
                   **{k: event.get(k) for k in ("provider", "model", "ok", "reason", "ms") if k in event}})

    def close(self) -> dict:
        with self._lock:
            self.closed = True
            calls = list(self.calls)
        ok = sum(1 for c in calls if c["ok"])
        last = calls[-1] if calls else {}
        return {"calls": len(calls), "ok": ok, "failed": len(calls) - ok, "provider": last.get("provider"),
                "model": last.get("model"), "reasons": [c["reason"] for c in calls if not c["ok"]]}


_executor = ThreadPoolExecutor(max_workers=8, thread_name_prefix="ai-tool")


def _observed(recorder, func, ctx, args):
    if recorder is None:
        return func(ctx, args)
    with observe_calls(recorder):  # luồng của executor không mang theo ContextVar, nên đặt lại ở đây
        return func(ctx, args)


def _kind(outcome: str, result: dict) -> str:
    return classify(outcome, result.get("code"), result.get("status"), (result.get("details") or {}).get("reason"))


def _call_with_timeout(tool: Tool, ctx: ToolContext, args: BaseModel, recorder=None) -> tuple[str, dict]:
    future = _executor.submit(_observed, recorder, tool.func, ctx, args)
    try:
        result = future.result(timeout=tool.timeout_s)
    except FutureTimeout:
        return "TIMEOUT", {"message": f"Tool {tool.name} quá {tool.timeout_s} giây."}
    except AIError as exc:
        return "ERROR", {"message": exc.message, "code": exc.code, "details": exc.details,
                         "status": exc.status_code}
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
    recoveries = conn.execute("SELECT * FROM ai_trace_recoveries WHERE trace_code = ? ORDER BY id", (code,)).fetchall()
    state = loads(row["state_json"])
    return {
        "code": row["code"], "feature": row["feature"], "subject_ref": row["subject_ref"],
        "username": row["username"], "status": row["status"], "stop_reason": row["stop_reason"],
        "steps_used": row["steps_used"], "output": state.get("data", {}).get("output"),
        "created_at": row["created_at"], "updated_at": row["updated_at"],
        "steps": [{"seq": s["seq"], "tool": s["tool"], "args": loads(s["args_json"]), "outcome": s["outcome"],
                   "result_summary": s["result_summary"], "sources": loads(s["sources_json"]),
                   "attempt": s["attempt"], "duration_ms": s["duration_ms"], "created_at": s["created_at"],
                   "llm": loads(s["llm_json"]) if s["llm_json"] else None}
                  for s in steps],
        "skipped": state.get("data", {}).get("skipped", []),
        "decisions": state.get("data", {}).get("decisions", []),  # ai chọn từng bước (LLMPlanner)
        "recoveries": [{"seq": r["seq"], "tool": r["tool"], "outcome": r["outcome"], "error_code": r["error_code"],
                        "allowed": loads(r["allowed_json"]), "action": r["action"], "decided_by": r["decided_by"],
                        "reason": r["reason"], "question": r["question"], "prompt_version": r["prompt_version"],
                        "created_at": r["created_at"]} for r in recoveries],
    }
