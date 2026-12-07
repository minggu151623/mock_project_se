"""Xác thực bằng phiên của core. Dịch vụ AI không có tài khoản riêng.

Token lấy từ header `Authorization: Bearer` hoặc cookie `session_token` (cookie do core đặt
khi đăng nhập qua proxy của cổng AI). Token chỉ giữ trong bộ nhớ khi xử lý request,
không lưu vào DB, log hay trace (AI-NFR-01).
"""

from __future__ import annotations

from dataclasses import dataclass, field

from fastapi import Request

from .errors import Conflict, Forbidden, Unauthorized

ALL_ROLES = frozenset({"SAL", "DSP", "WHS", "FIN", "MGR", "ADM"})
# Vai trò được xem kết quả, trace, job và chứng từ AI của người khác. Chỉ MGR ("xem toàn bộ nghiệp vụ").
# ADM không có: core không cho ADM đọc dữ liệu nghiệp vụ, AI không được mở rộng hơn core.
CROSS_USER_READERS = frozenset({"MGR"})
# Cổng web gửi kèm tên người dùng mà tab đang hiển thị. Cookie phiên dùng chung giữa các tab: nếu tab khác vừa
# đăng nhập người khác, request từ tab cũ bị từ chối thay vì chạy và ghi audit dưới tên người mới.
EXPECTED_USER_HEADER = "X-AI-Expected-User"


@dataclass(frozen=True)
class AIUser:
    username: str
    roles: frozenset[str]
    token: str = field(repr=False)

    def has_any(self, roles: frozenset[str]) -> bool:
        return bool(self.roles & roles)


def token_from_request(request: Request) -> str:
    header = (request.headers.get("Authorization") or "").strip()
    if header:
        parts = header.split(None, 1)
        if len(parts) == 2 and parts[0].lower() == "bearer" and parts[1].strip():
            return parts[1].strip()
        raise Unauthorized("Header Authorization không đúng định dạng Bearer token.")
    cookie = request.cookies.get("session_token")
    if cookie:
        return cookie
    raise Unauthorized("Cần đăng nhập.")


def current_user(request: Request) -> AIUser:
    token = token_from_request(request)
    me = request.app.state.core.me(token)
    if me.get("status") != "ACTIVE":
        raise Unauthorized("Tài khoản không còn hoạt động.")
    if me.get("must_change_password"):
        raise Forbidden("Cần đổi mật khẩu trên cổng nội bộ trước khi dùng AI.",
                        code="PASSWORD_CHANGE_REQUIRED")
    expected = (request.headers.get(EXPECTED_USER_HEADER) or "").strip()
    if expected and expected != me["username"]:
        raise Conflict("Trình duyệt đã đăng nhập tài khoản khác ở tab khác. Tải lại trang trước khi thao tác.",
                       code="SESSION_USER_CHANGED")
    return AIUser(username=me["username"], roles=frozenset(me.get("roles") or []), token=token)


def require_roles(user: AIUser, allowed: frozenset[str]) -> AIUser:
    if not user.has_any(allowed):
        raise Forbidden("Bạn không có quyền dùng chức năng này.",
                        details={"required_roles": sorted(allowed)})
    return user
