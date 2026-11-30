"""Router của tính năng mẫu. Các phần AI2→AI5 tạo file api_<phần>.py theo cùng cách."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from pydantic import Field

from . import demo
from .api_common import Body, get_conn, now_of, user_dep
from .auth import AIUser

router = APIRouter(prefix="/ai/demo")


class SummaryIn(Body):
    request_code: str = Field(pattern=r"^REQ-\d{6}$")


@router.post("/request-summary")
def request_summary(body: SummaryIn, request: Request, user: AIUser = Depends(user_dep), conn=Depends(get_conn)):
    st = request.app.state
    now = now_of(request)
    st.limiter.guard(conn, user, demo.FEATURE, now)  # kill switch, vai trò, giới hạn
    return demo.summarize_request(conn, core=st.core, gateway=st.gateway, user=user,
                                  request_code=body.request_code, settings=st.settings, now=now)
