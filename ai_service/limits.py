"""Chặn trước mỗi lần gọi tính năng AI: kill switch, vai trò, số request/phút, ngân sách token/ngày."""

from __future__ import annotations

import threading
from collections import defaultdict, deque
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from . import features, store
from .auth import AIUser, require_roles
from .errors import FeatureDisabled, LimitExceeded

VN = ZoneInfo("Asia/Ho_Chi_Minh")


def vn_day_start(now: datetime) -> datetime:
    local = now.astimezone(VN)
    return local.replace(hour=0, minute=0, second=0, microsecond=0)


class Limiter:
    def __init__(self, settings):
        self.settings = settings
        self._lock = threading.Lock()
        self._hits: dict[tuple[str, str], deque] = defaultdict(deque)

    def guard(self, conn, user: AIUser, feature: str, now: datetime) -> features.FeatureSpec:
        spec = features.get(feature)
        if not store.feature_enabled(conn, feature):
            raise FeatureDisabled(feature)
        require_roles(user, spec.roles)
        self._rate(user.username, spec, now)
        self.check_budget(conn, user.username, spec, now)
        return spec

    def _rate(self, username: str, spec: features.FeatureSpec, now: datetime) -> None:
        limit = spec.requests_per_minute or self.settings.requests_per_minute
        window_start = now - timedelta(minutes=1)
        with self._lock:
            hits = self._hits[(username, spec.name)]
            while hits and hits[0] <= window_start:
                hits.popleft()
            if len(hits) >= limit:
                raise LimitExceeded("Bạn gửi quá nhiều yêu cầu AI. Thử lại sau một phút.",
                                    details={"feature": spec.name, "limit_per_minute": limit})
            hits.append(now)

    def check_budget(self, conn, username: str, spec: features.FeatureSpec, now: datetime) -> None:
        budget = spec.daily_tokens_per_user or self.settings.daily_tokens_per_user
        used = store.tokens_used_since(conn, username, vn_day_start(now))
        if used >= budget:
            raise LimitExceeded("Đã dùng hết hạn mức AI trong ngày. Tiếp tục thao tác thủ công.",
                                code="AI_BUDGET_EXCEEDED",
                                details={"feature": spec.name, "daily_tokens": budget, "fallback": "MANUAL"})
