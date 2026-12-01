"""API phân tích yêu cầu khách hàng của AI1."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from pydantic import Field
from typing import Any

from . import intake
from .api_common import Body, get_conn, now_of, user_dep
from .auth import AIUser

router = APIRouter(prefix="/ai/intake", tags=["AI1 – Tiếp nhận yêu cầu"])


class AnalyzeRequestIn(Body):
    message: str = Field(min_length=1, max_length=5000)
    contact: dict = Field(default_factory=dict)
    request_code: str | None = Field(default=None, pattern=r"^REQ-\d{6}$")


class CorrectPendingFieldsIn(Body):
    result_code: str = Field(pattern=r"^AIR-\d{6}$")
    result_version: int = Field(ge=1)
    corrections: dict[str, Any]


class ReviewIntakeIn(Body):
    result_code: str = Field(pattern=r"^AIR-\d{6}$")
    result_version: int = Field(ge=1)
    corrections: dict[str, Any]


@router.patch("/pending-actions/{action_code}/fields")
def correct_pending_fields(action_code: str, body: CorrectPendingFieldsIn, request: Request,
                           user: AIUser = Depends(user_dep), conn=Depends(get_conn)):
    state = request.app.state
    now = now_of(request)
    state.limiter.guard(conn, user, intake.FEATURE, now)
    return intake.correct_pending_fields(
        conn, action_code=action_code, result_code=body.result_code,
        result_version=body.result_version, corrections=body.corrections, user=user, now=now,
    )


@router.patch("/pending-actions/{action_code}/review")
def review_intake(action_code: str, body: ReviewIntakeIn, request: Request,
                  user: AIUser = Depends(user_dep), conn=Depends(get_conn)):
    state = request.app.state
    now = now_of(request)
    state.limiter.guard(conn, user, intake.FEATURE, now)
    return intake.correct_intake_review(
        conn, action_code=action_code, result_code=body.result_code,
        result_version=body.result_version, corrections=body.corrections, user=user, now=now,
    )


@router.patch("/results/{result_code}/review")
def review_result(result_code: str, body: ReviewIntakeIn, request: Request,
                  user: AIUser = Depends(user_dep), conn=Depends(get_conn)):
    state = request.app.state
    now = now_of(request)
    state.limiter.guard(conn, user, intake.FEATURE, now)
    return intake.correct_intake_review(
        conn, action_code=None, result_code=result_code, result_version=body.result_version,
        corrections=body.corrections, user=user, now=now,
    )

@router.post("/analyze")
def analyze_request(body: AnalyzeRequestIn, request: Request,
                    user: AIUser = Depends(user_dep), conn=Depends(get_conn)):
    state = request.app.state
    now = now_of(request)
    state.limiter.guard(conn, user, intake.FEATURE, now)
    return intake.analyze(
        conn, core=state.core, gateway=state.gateway, user=user, message=body.message,
        contact=body.contact, request_code=body.request_code, settings=state.settings, now=now,
    )
