"""Router của AI5 – Section 5: các Agent theo quy trình (WAA-02, WAA-04, WAA-05).

Mọi endpoint gọi limiter.guard trước (kill switch, vai trò, giới hạn). Không endpoint nào ghi vào core.
Endpoint `.../stream` chạy cùng logic nhưng trả text/event-stream: từng bước của Agent được gửi ngay khi xảy ra,
sự kiện cuối là `result` (giống body của endpoint thường) hoặc `error` (giống dạng lỗi JSON chung).
"""

from __future__ import annotations

import json
import logging
import queue
import threading
from datetime import date, datetime
from typing import Annotated, Callable, Literal

from fastapi import APIRouter, Depends, Query, Request
from fastapi.encoders import jsonable_encoder
from fastapi.responses import StreamingResponse
from pydantic import Field, StringConstraints

from .api_common import Body, get_conn, now_of, user_dep
from .auth import AIUser
from .db import connect
from .errors import AIError
from .waa import change, complaint, incident, reconcile, request_completion
from .waa.common import vn_date

router = APIRouter(prefix="/ai/waa", tags=["AI5 – Agent theo quy trình"])

RunCode = Annotated[str, StringConstraints(pattern=r"^RCN-\d{6}$")]
IssueCode = Annotated[str, StringConstraints(pattern=r"^RCI-\d{6}$")]
NoteText = Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)]


log = logging.getLogger(__name__)
HEARTBEAT_S = 10.0


def _guard(request: Request, conn, user: AIUser, feature: str) -> datetime:
    now = now_of(request)
    request.app.state.limiter.guard(conn, user, feature, now)
    return now


def _sse(event: dict) -> str:
    return f"event: {event['type']}\ndata: {json.dumps(jsonable_encoder(event), ensure_ascii=False)}\n\n"


def _stream(request: Request, work: Callable[[object, Callable[[dict], None]], dict]) -> StreamingResponse:
    """Chạy `work(conn, on_event)` ở luồng riêng với kết nối DB riêng, gửi sự kiện về trình duyệt khi có.

    Kiểm quyền, kill switch và giới hạn đã chạy trước khi gọi hàm này, nên lỗi ở bước đó vẫn trả JSON như thường.
    Người dùng đóng trang giữa chừng thì Agent vẫn chạy xong và lưu trace.
    """
    db_path = request.app.state.settings.db_path
    rid = getattr(request.state, "request_id", "-")
    events: queue.Queue = queue.Queue()

    def worker() -> None:
        conn = connect(db_path)
        try:
            events.put({"type": "result", "data": work(conn, events.put)})
        except AIError as exc:
            events.put({"type": "error", "status": exc.status_code,
                        "error": {"code": exc.code, "message": exc.message, "details": exc.details}})
        except Exception:
            log.exception("Unhandled error in agent stream request_id=%s", rid)
            events.put({"type": "error", "status": 500,
                        "error": {"code": "INTERNAL_ERROR", "message": f"Lỗi dịch vụ AI. Mã tra cứu: {rid}.",
                                  "details": {}}})
        finally:
            conn.close()
            events.put(None)

    threading.Thread(target=worker, name="ai-agent-stream", daemon=True).start()

    def body():
        while True:
            try:
                event = events.get(timeout=HEARTBEAT_S)
            except queue.Empty:
                yield ": ping\n\n"  # giữ kết nối khi một bước chạy lâu (gọi model)
                continue
            if event is None:
                return
            yield _sse(event)

    return StreamingResponse(body(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


# ---------- WAA-05 đối soát cuối ngày ----------


def _reconcile(st, user: AIUser, now: datetime):
    def work(conn, on_event=None) -> dict:
        run = reconcile.run(conn, core=st.core, gateway=st.gateway, user=user, settings=st.settings, now=now,
                            on_event=on_event)
        issues = reconcile.list_issues(conn, user=user, business_date=date.fromisoformat(run["business_date"]))
        return {"run": run, "issues": issues}
    return work


@router.post("/reconcile/run")
def reconcile_run(request: Request, user: AIUser = Depends(user_dep), conn=Depends(get_conn)):
    now = _guard(request, conn, user, reconcile.FEATURE)
    return _reconcile(request.app.state, user, now)(conn)


@router.post("/reconcile/run/stream")
def reconcile_run_stream(request: Request, user: AIUser = Depends(user_dep), conn=Depends(get_conn)):
    """Như /reconcile/run, nhưng gửi từng bước của Agent về ngay (text/event-stream)."""
    now = _guard(request, conn, user, reconcile.FEATURE)
    return _stream(request, _reconcile(request.app.state, user, now))


@router.get("/reconcile/issues")
def reconcile_issues(request: Request, business_date: date | None = None,
                     status: Literal["OPEN", "DONE", "NOT_AN_ISSUE", "CLEARED"] | None = None,
                     user: AIUser = Depends(user_dep), conn=Depends(get_conn)):
    now = _guard(request, conn, user, reconcile.FEATURE)
    return reconcile.list_issues(conn, user=user, business_date=business_date or vn_date(now), status=status)


@router.get("/reconcile/issues/{code}")
def reconcile_issue(code: IssueCode, request: Request, user: AIUser = Depends(user_dep), conn=Depends(get_conn)):
    _guard(request, conn, user, reconcile.FEATURE)
    return reconcile.get_issue(conn, code, user=user)


class CloseIssueIn(Body):
    status: Literal["DONE", "NOT_AN_ISSUE"]
    note: NoteText | None = None
    version: int = Field(ge=1)


@router.post("/reconcile/issues/{code}/close")
def reconcile_close(code: IssueCode, body: CloseIssueIn, request: Request, user: AIUser = Depends(user_dep),
                    conn=Depends(get_conn)):
    now = _guard(request, conn, user, reconcile.FEATURE)
    return reconcile.close_issue(conn, code, user=user, status=body.status, note=body.note, version=body.version,
                                 now=now)


@router.get("/reconcile/runs")
def reconcile_runs(request: Request, business_date: date | None = None, user: AIUser = Depends(user_dep),
                   conn=Depends(get_conn)):
    now = _guard(request, conn, user, reconcile.FEATURE)
    return {"items": reconcile.list_runs(conn, user=user, business_date=business_date or vn_date(now))}


@router.get("/reconcile/runs/{code}")
def reconcile_run_detail(code: RunCode, request: Request, user: AIUser = Depends(user_dep), conn=Depends(get_conn)):
    _guard(request, conn, user, reconcile.FEATURE)
    return reconcile.get_run(conn, code, user=user)


# ---------- WAA-02 sự cố vận tải ----------


class IncidentIn(Body):
    trip_code: str = Field(pattern=r"^TRP-\d{6}$")
    description: str = Field(min_length=10, max_length=3000)
    # Chứng từ cần tóm tắt (tùy chọn): mã tệp trên core hoặc mã chứng từ đã tải lên AI3.
    attachment_code: str | None = Field(default=None, pattern=r"^ATT-\d{6}$")
    document_code: str | None = Field(default=None, pattern=r"^IDP-\d{6}$")
    external_data_approved: bool = False


def _incident_evidence(body: IncidentIn) -> dict | None:
    if not (body.attachment_code or body.document_code):
        return None
    evidence = {k: v for k, v in (("attachment_code", body.attachment_code),
                                  ("document_code", body.document_code)) if v}
    evidence["external_data_approved"] = body.external_data_approved
    return evidence


@router.post("/incidents/analyze")
def incident_analyze(body: IncidentIn, request: Request, user: AIUser = Depends(user_dep), conn=Depends(get_conn)):
    now = _guard(request, conn, user, incident.FEATURE)
    st = request.app.state
    evidence = _incident_evidence(body)
    return incident.analyze(conn, core=st.core, gateway=st.gateway, user=user, trip_code=body.trip_code,
                            description=body.description, settings=st.settings, now=now, evidence=evidence)


@router.post("/incidents/analyze/stream")
def incident_analyze_stream(body: IncidentIn, request: Request, user: AIUser = Depends(user_dep),
                            conn=Depends(get_conn)):
    """Như /incidents/analyze, nhưng gửi từng bước của Agent về ngay (text/event-stream)."""
    now = _guard(request, conn, user, incident.FEATURE)
    st = request.app.state
    evidence = _incident_evidence(body)
    return _stream(request, lambda c, on_event: incident.analyze(
        c, core=st.core, gateway=st.gateway, user=user, trip_code=body.trip_code, description=body.description,
        settings=st.settings, now=now, evidence=evidence, on_event=on_event))


# ---------- WAA-01 hoàn thiện yêu cầu ----------


class RequestCompletionIn(Body):
    message: str = Field(min_length=1, max_length=5000)
    contact: dict = Field(default_factory=dict)
    request_code: str | None = Field(default=None, pattern=r"^REQ-\d{6}$")
    ignore_duplicates: bool = False


@router.post("/requests/complete")
def request_complete(body: RequestCompletionIn, request: Request, user: AIUser = Depends(user_dep),
                     conn=Depends(get_conn)):
    now = _guard(request, conn, user, request_completion.FEATURE)
    return _request_completion(request.app.state, user, body, now)(conn)


@router.post("/requests/complete/stream")
def request_complete_stream(body: RequestCompletionIn, request: Request, user: AIUser = Depends(user_dep),
                            conn=Depends(get_conn)):
    """Như /requests/complete, nhưng gửi từng bước của Agent về ngay (text/event-stream)."""
    now = _guard(request, conn, user, request_completion.FEATURE)
    return _stream(request, _request_completion(request.app.state, user, body, now))


def _request_completion(st, user: AIUser, body: RequestCompletionIn, now: datetime):
    def work(conn, on_event=None) -> dict:
        return request_completion.analyze(
            conn, core=st.core, gateway=st.gateway, user=user, message=body.message, contact=body.contact,
            request_code=body.request_code, ignore_duplicates=body.ignore_duplicates, settings=st.settings, now=now,
            on_event=on_event)
    return work


# ---------- WAA-03 khiếu nại ----------


class ComplaintIn(Body):
    description: str = Field(min_length=10, max_length=3000)
    related_code: str | None = Field(default=None, pattern=r"^(ORD|REQ|TRP|RNT|LOT)-\d{6}$")
    channel: Literal["PHONE", "EMAIL", "WEBSITE", "IN_PERSON", "OTHER"] = "OTHER"


@router.post("/complaints/analyze")
def complaint_analyze(body: ComplaintIn, request: Request, user: AIUser = Depends(user_dep),
                      conn=Depends(get_conn)):
    now = _guard(request, conn, user, complaint.FEATURE)
    return _complaint(request.app.state, user, body, now)(conn)


@router.post("/complaints/analyze/stream")
def complaint_analyze_stream(body: ComplaintIn, request: Request, user: AIUser = Depends(user_dep),
                             conn=Depends(get_conn)):
    """Như /complaints/analyze, nhưng gửi từng bước của Agent về ngay (text/event-stream)."""
    now = _guard(request, conn, user, complaint.FEATURE)
    return _stream(request, _complaint(request.app.state, user, body, now))


def _complaint(st, user: AIUser, body: ComplaintIn, now: datetime):
    def work(conn, on_event=None) -> dict:
        return complaint.analyze(conn, core=st.core, gateway=st.gateway, user=user, text=body.description,
                                 related_code=body.related_code, channel=body.channel, settings=st.settings, now=now,
                                 on_event=on_event)
    return work


# ---------- WAA-04 đề nghị thay đổi ----------


class ChangeIn(Body):
    order_code: str = Field(pattern=r"^ORD-\d{6}$")
    description: str = Field(min_length=3, max_length=2000)
    change_type: Literal["CANCEL", "RESCHEDULE", "CHANGE_ADDRESS", "CHANGE_CARGO", "CHANGE_LINES", "OTHER"] | None = None
    new_start: datetime | None = None
    new_end: datetime | None = None


@router.post("/changes/analyze")
def change_analyze(body: ChangeIn, request: Request, user: AIUser = Depends(user_dep), conn=Depends(get_conn)):
    now = _guard(request, conn, user, change.FEATURE)
    return _change(request.app.state, user, body, now)(conn)


@router.post("/changes/analyze/stream")
def change_analyze_stream(body: ChangeIn, request: Request, user: AIUser = Depends(user_dep), conn=Depends(get_conn)):
    """Như /changes/analyze, nhưng gửi từng bước của Agent về ngay (text/event-stream)."""
    now = _guard(request, conn, user, change.FEATURE)
    return _stream(request, _change(request.app.state, user, body, now))


def _change(st, user: AIUser, body: ChangeIn, now: datetime):
    inp = body.model_dump()
    for key in ("new_start", "new_end"):
        if inp[key] is not None:
            inp[key] = inp[key].isoformat()

    def work(conn, on_event=None) -> dict:
        return change.analyze(conn, core=st.core, gateway=st.gateway, user=user, inp=inp, settings=st.settings,
                              now=now, on_event=on_event)
    return work
