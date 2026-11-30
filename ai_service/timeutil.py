"""Giờ UTC dạng 2026-12-01T01:00:00Z, cùng quy ước với core."""

from datetime import datetime, timezone


def system_now() -> datetime:
    return datetime.now(timezone.utc)


def to_db(value: datetime) -> str:
    if value.tzinfo is None:
        raise ValueError("Thời điểm phải có múi giờ")
    return value.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def from_db(value: str) -> datetime:
    return datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
