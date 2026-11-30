"""Phần dùng chung cho router của dịch vụ AI."""

from __future__ import annotations

from datetime import datetime
from typing import Annotated

from fastapi import Depends, Request
from pydantic import BaseModel, ConfigDict, StringConstraints

from .auth import AIUser, current_user, require_roles
from .db import connect


class Body(BaseModel):
    """Cấm trường lạ, tự cắt khoảng trắng."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


ReasonText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=500)]
CommentText = Annotated[str, StringConstraints(strip_whitespace=True, max_length=1000)]
CodeText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=40,
                                            pattern=r"^[A-Z]{2,4}-\d{6}$")]


def get_conn(request: Request):
    conn = connect(request.app.state.settings.db_path)
    try:
        yield conn
    finally:
        conn.close()


def now_of(request: Request) -> datetime:
    return request.app.state.clock()


def user_dep(request: Request) -> AIUser:
    return current_user(request)


def role_dependency(*roles: str):
    allowed = frozenset(roles)

    def dep(user: AIUser = Depends(user_dep)) -> AIUser:
        return require_roles(user, allowed)

    return dep
