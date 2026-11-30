"""Phiên của tài khoản dịch vụ cho job nền (dự báo, bản tin đầu ngày, đối soát cuối ngày).

ADM tạo tài khoản (ví dụ `svc_ai_batch`) trên màn ADM-02 của core, chỉ cấp vai trò tối thiểu cần đọc.
Mật khẩu đặt trong biến môi trường AI_SVC_USERNAME / AI_SVC_PASSWORD, không commit.
Phiên core hết hạn sau 30 phút không hoạt động, nên gặp 401 thì đăng nhập lại một lần.
"""

from __future__ import annotations

import threading
from typing import Callable, TypeVar

from .auth import AIUser
from .core_client import CoreClient
from .errors import Unauthorized

T = TypeVar("T")


class ServiceSession:
    def __init__(self, core: CoreClient, username: str | None, password: str | None):
        if not username or not password:
            raise RuntimeError("Chưa cấu hình AI_SVC_USERNAME / AI_SVC_PASSWORD cho job nền")
        self.core = core
        self._username = username
        self._password = password
        self._lock = threading.Lock()
        self._user: AIUser | None = None

    def user(self) -> AIUser:
        with self._lock:
            if self._user is None:
                self._user = self._login()
            return self._user

    def call(self, fn: Callable[[AIUser], T]) -> T:
        try:
            return fn(self.user())
        except Unauthorized:
            with self._lock:
                self._user = self._login()
            return fn(self._user)

    def _login(self) -> AIUser:
        res = self.core.login(self._username, self._password)
        token = res["token"]
        me = self.core.me(token)
        if me.get("must_change_password"):
            raise RuntimeError("Tài khoản dịch vụ cần đổi mật khẩu trên cổng nội bộ trước")
        return AIUser(username=me["username"], roles=frozenset(me.get("roles") or []), token=token)
