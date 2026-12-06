"""API AI6 / MAA-01 and MAA-02."""

from datetime import date, timedelta
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query, Request
from pydantic import Field, StringConstraints

from .analytics import bulletin, query, quality
from .analytics.metrics import describe
from .api_common import Body, get_conn, now_of, role_dependency, user_dep
from .auth import AIUser
from .errors import ValidationFailed

router = APIRouter(prefix="/ai/analytics", tags=["AI6"])
bulletin_reader = role_dependency("MGR")
quality_reader = role_dependency("ADM", "MGR")


@router.get("/quality")
def quality_report(request: Request, days: int = Query(7, ge=1, le=90),
                   _: AIUser = Depends(quality_reader), conn=Depends(get_conn)):
    return quality.report(conn, since=now_of(request) - timedelta(days=days),
                          settings=request.app.state.settings)


class QueryIn(Body):
    question: str = Field(min_length=5, max_length=500)
    start: date | None = None
    end: date | None = None


@router.get("/query/metrics")
def query_metrics(request: Request, user: AIUser = Depends(user_dep)):
    dashboard = request.app.state.core.get("/api/fe2/dashboard", user.token)
    return {"metrics": [describe(metric) for metric in dashboard["metrics"]]}


@router.post("/query")
def ask(body: QueryIn, request: Request, user: AIUser = Depends(user_dep), conn=Depends(get_conn)):
    st = request.app.state
    now = now_of(request)
    st.limiter.guard(conn, user, query.FEATURE, now)
    return query.ask(conn, core=st.core, gateway=st.gateway, user=user, question=body.question,
                     start=body.start, end=body.end, now=now)


class BulletinItemStateIn(Body):
    viewed: bool | None = None
    assigned_to: Annotated[str, StringConstraints(min_length=1, max_length=100)] | None = None


class BulletinRunIn(Body):
    source_types: list[Literal["TRIP", "RENTAL", "ORDER", "WAREHOUSE", "SCHEDULE", "RECEIVABLE",
                               "INCIDENT", "EVIDENCE", "WAREHOUSE_DOC", "RISK_TRIP", "RISK_RENTAL"]] | None = None
    min_priority: Literal["HIGH", "CRITICAL"] = "HIGH"


BulletinItemCode = Annotated[str, StringConstraints(pattern=r"^(?:[A-Z]{2,4}-\d{6}|(?:INC|EVD|DOC|RISK):[A-Z]{2,4}-\d{6})$", max_length=24)]


def _bulletin_scheduler_status(request: Request, conn) -> dict:
    worker = getattr(request.app.state, "bulletin_worker", None)
    if worker is None:
        status = {"enabled": False, "run_at": request.app.state.settings.maa02_run_at,
                  "timezone": "Asia/Ho_Chi_Minh"}
    else:
        status = worker.status()
    latest = conn.execute(
        "SELECT status, error, updated_at FROM ai_jobs WHERE kind=? ORDER BY id DESC LIMIT 1",
        (bulletin.JOB_KIND,),
    ).fetchone()
    status["last_job"] = dict(latest) if latest is not None else None
    return status


@router.get("/bulletin")
def get_bulletin(request: Request, on_date: date | None = Query(None, alias="date"),
                 user: AIUser = Depends(bulletin_reader),
                 conn=Depends(get_conn)):
    now = now_of(request)
    st = request.app.state
    st.limiter.guard(conn, user, bulletin.FEATURE, now)
    requested_date = on_date or bulletin.local_date(now)
    return {
        "bulletin": bulletin.get(conn, requested_date, user.username),
        "scheduler": _bulletin_scheduler_status(request, conn),
    }


@router.post("/bulletin/run")
def run_bulletin(request: Request, body: BulletinRunIn | None = None,
                 user: AIUser = Depends(bulletin_reader), conn=Depends(get_conn)):
    now = now_of(request)
    st = request.app.state
    st.limiter.guard(conn, user, bulletin.FEATURE, now)
    filters = body or BulletinRunIn()
    result = bulletin.generate_for_date(conn, core=st.core, user=user, now=now,
                                        source_types=filters.source_types, min_priority=filters.min_priority)
    return {"bulletin": bulletin.get(conn, date.fromisoformat(result["date"]), user.username),
            "scheduler": _bulletin_scheduler_status(request, conn)}


@router.patch("/bulletin/{on_date}/items/{item_code}")
def update_bulletin_item(on_date: date, item_code: BulletinItemCode, body: BulletinItemStateIn, request: Request,
                         user: AIUser = Depends(bulletin_reader), conn=Depends(get_conn)):
    now = now_of(request)
    request.app.state.limiter.guard(conn, user, bulletin.FEATURE, now)
    fields = body.model_fields_set
    if not fields:
        raise ValidationFailed("Cần gửi trạng thái đã xem hoặc người được giao.")
    if "viewed" in fields and body.viewed is None:
        raise ValidationFailed("Trường viewed phải là true hoặc false.", details={"field": "viewed"})
    bulletin.set_item_state(
        conn, bulletin_date=on_date, item_code=item_code, username=user.username, now=now,
        viewed=body.viewed, assigned_to=body.assigned_to,
        update_viewed="viewed" in fields, update_assignment="assigned_to" in fields,
    )
    return {"bulletin": bulletin.get(conn, on_date, user.username)}
