"""Danh sách tính năng AI. Mỗi phần (AI2→AI5) đăng ký tính năng của mình ở đây.

Quyền dữ liệu do core kiểm. `roles` ở đây chỉ quyết định ai thấy và gọi được tính năng.
"""

from __future__ import annotations

from dataclasses import dataclass

from .auth import ALL_ROLES


@dataclass(frozen=True)
class FeatureSpec:
    name: str
    title: str
    owner: str
    roles: frozenset[str]
    default_enabled: bool = True
    automation_level: str = "A1"  # A0: tham khảo; A1: AI đề xuất, người có quyền xác nhận
    requests_per_minute: int | None = None
    daily_tokens_per_user: int | None = None
    max_agent_steps: int | None = None


FEATURES: dict[str, FeatureSpec] = {}


def register(spec: FeatureSpec) -> FeatureSpec:
    if spec.name in FEATURES and FEATURES[spec.name] != spec:
        raise ValueError(f"Tính năng {spec.name} đã được đăng ký với cấu hình khác")
    unknown = spec.roles - ALL_ROLES
    if unknown:
        raise ValueError(f"Vai trò không tồn tại: {sorted(unknown)}")
    FEATURES[spec.name] = spec
    return spec


def get(name: str) -> FeatureSpec:
    from .errors import NotFound

    spec = FEATURES.get(name)
    if spec is None:
        raise NotFound("Không có tính năng AI này.", details={"feature": name})
    return spec


# Tính năng mẫu của nền tảng: tóm tắt một yêu cầu dịch vụ và đề xuất ghi phần làm rõ.
# Đi đủ đường: đọc core bằng token người dùng → model → kết quả → feedback → pending_action.
DEMO_REQUEST_SUMMARY = register(FeatureSpec(
    name="demo_request_summary",
    title="Mẫu nền tảng: tóm tắt yêu cầu dịch vụ",
    owner="AI1",
    roles=frozenset({"SAL", "MGR"}),
))


AI1_INTAKE = register(FeatureSpec(
    name="ai1_customer_intake",
    title="Tiếp nhận và hiểu yêu cầu khách hàng",
    owner="AI1",
    roles=frozenset({"SAL"}),
))
