"""API nền tảng: tính năng, cấu hình, kết quả, feedback, pending_action, trace, job, mức dùng."""

from __future__ import annotations

from datetime import timedelta
from typing import Any, Literal

from fastapi import APIRouter, Depends, Query, Request
from pydantic import Field

from . import jobs, pending, store
from .agent.runtime import get_trace
from .api_common import Body, CodeText, CommentText, ReasonText, get_conn, now_of, role_dependency, user_dep
from .auth import CROSS_USER_READERS, AIUser
from .errors import NotFound

router = APIRouter(prefix="/ai")
admin_only = role_dependency("ADM")
usage_readers = role_dependency("ADM", "MGR")


@router.get("/health")
def health(request: Request):
    core = request.app.state.core
    return {"status": "ok", "core_breaker": core.breaker.state, "llm_provider": request.app.state.gateway.provider.name}


@router.get("/me")
def me(user: AIUser = Depends(user_dep), conn=Depends(get_conn)):
    return {"username": user.username, "roles": sorted(user.roles),
            "features": store.list_features(conn, user.roles)}


# ---------- Bật/tắt và phiên bản (ADM) ----------


class FeatureToggleIn(Body):
    enabled: bool
    reason: ReasonText


@router.get("/admin/features")
def admin_features(_: AIUser = Depends(admin_only), conn=Depends(get_conn)):
    return {"items": store.list_features(conn)}


@router.put("/admin/features/{name}")
def toggle_feature(name: str, body: FeatureToggleIn, request: Request, user: AIUser = Depends(admin_only),
                   conn=Depends(get_conn)):
    return store.set_feature(conn, name, enabled=body.enabled, reason=body.reason, actor=user.username,
                             now=now_of(request))


class VersionIn(Body):
    kind: Literal["PROMPT", "MODEL", "INDEX", "RULE", "PIPELINE"]
    version: str = Field(min_length=1, max_length=60, pattern=r"^[A-Za-z0-9._-]+$")
    payload: dict[str, Any] = Field(default_factory=dict)
    eval_report: str | None = Field(None, max_length=500)
    activate: bool = False


class ActivateIn(Body):
    reason: ReasonText


@router.get("/admin/features/{name}/versions")
def versions(name: str, _: AIUser = Depends(admin_only), conn=Depends(get_conn)):
    return {"items": store.list_versions(conn, name)}


@router.post("/admin/features/{name}/versions", status_code=201)
def add_version(name: str, body: VersionIn, request: Request, user: AIUser = Depends(admin_only),
                conn=Depends(get_conn)):
    return store.register_version(conn, feature=name, kind=body.kind, version=body.version, payload=body.payload,
                                  eval_report=body.eval_report, activate=body.activate, actor=user.username,
                                  now=now_of(request))


@router.post("/admin/features/{name}/versions/{kind}/{version}/activate")
def activate(name: str, kind: str, version: str, body: ActivateIn, request: Request,
             user: AIUser = Depends(admin_only), conn=Depends(get_conn)):
    return store.activate_version(conn, feature=name, kind=kind, version=version, actor=user.username,
                                  reason=body.reason, now=now_of(request))


@router.get("/admin/usage")
def usage(request: Request, days: int = Query(7, ge=1, le=90), _: AIUser = Depends(usage_readers),
          conn=Depends(get_conn)):
    since = now_of(request) - timedelta(days=days)
    return {"since_days": days, "items": store.usage_summary(conn, since=since),
            "feedback_items": store.feedback_summary(conn, since=since)}


# ---------- Kết quả và feedback ----------


class FeedbackIn(Body):
    decision: Literal["ACCEPT", "EDIT", "REJECT"]
    result_version: int = Field(ge=1)
    corrected: dict[str, Any] | None = None
    comment: CommentText | None = None


def _own_result(conn, code: str, user: AIUser) -> dict:
    result = store.get_result(conn, code)
    if result["username"] != user.username and not (user.roles & CROSS_USER_READERS):
        raise NotFound("Không có kết quả AI này.", details={"code": code})
    return result


@router.get("/results/{code}")
def result(code: CodeText, user: AIUser = Depends(user_dep), conn=Depends(get_conn)):
    return _own_result(conn, code, user)


@router.post("/results/{code}/feedback")
def feedback(code: CodeText, body: FeedbackIn, request: Request, user: AIUser = Depends(user_dep),
             conn=Depends(get_conn)):
    return store.add_feedback(conn, code, decision=body.decision, result_version=body.result_version,
                              corrected=body.corrected, comment=body.comment, username=user.username,
                              now=now_of(request))


# ---------- pending_action ----------


@router.get("/pending-actions")
def list_actions(status: Literal["PENDING", "EXECUTING", "EXECUTED", "FAILED", "OUTCOME_UNKNOWN", "REJECTED",
                                 "EXPIRED"] | None = None,
                 user: AIUser = Depends(user_dep), conn=Depends(get_conn)):
    return {"items": pending.list_for(conn, user.username, status)}


@router.get("/pending-actions/{code}")
def get_action(code: CodeText, user: AIUser = Depends(user_dep), conn=Depends(get_conn)):
    action = pending.get(conn, code)
    if action["approver"] != user.username:
        raise NotFound("Không có đề xuất thao tác này.", details={"code": code})
    return action


@router.post("/pending-actions/{code}/confirm")
def confirm_action(code: CodeText, request: Request, user: AIUser = Depends(user_dep), conn=Depends(get_conn)):
    return pending.confirm(conn, request.app.state.core, code, user=user, now=now_of(request))


@router.post("/pending-actions/{code}/reject")
def reject_action(code: CodeText, request: Request, user: AIUser = Depends(user_dep), conn=Depends(get_conn)):
    return pending.reject(conn, code, user=user, now=now_of(request))


# ---------- Trace và job ----------


@router.get("/traces/{code}")
def trace(code: CodeText, user: AIUser = Depends(user_dep), conn=Depends(get_conn)):
    owner = None if user.roles & CROSS_USER_READERS else user.username
    return get_trace(conn, code, username=owner)


@router.get("/jobs/{code}")
def job(code: CodeText, user: AIUser = Depends(user_dep), conn=Depends(get_conn)):
    item = jobs.get(conn, code)
    if item["created_by"] != user.username and not (user.roles & CROSS_USER_READERS):
        raise NotFound("Không có job này.", details={"code": code})
    return item
