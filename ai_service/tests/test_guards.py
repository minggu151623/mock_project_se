"""Rào chắn: dịch vụ AI không đụng vào code, DB hay endpoint ghi ngoài danh sách của core."""

import re
from pathlib import Path

import pytest

from ai_service.core_client import WRITE_ALLOWLIST, CoreClient, check_write, core_path
from ai_service.errors import ValidationFailed, WriteNotAllowed

SERVICE_DIR = Path(__file__).resolve().parents[1]
FORBIDDEN = [
    re.compile(r"^\s*(from|import)\s+backend\b", re.M),
    re.compile(r"dev\.sqlite3"),
    re.compile(r"BE_DB_PATH"),
]


def _sources():
    return [p for p in SERVICE_DIR.rglob("*.py") if "tests" not in p.relative_to(SERVICE_DIR).parts]


def test_service_never_imports_core_or_opens_core_db():
    hits = [(str(p.relative_to(SERVICE_DIR)), pat.pattern) for p in _sources()
            for pat in FORBIDDEN if pat.search(p.read_text(encoding="utf-8"))]
    assert hits == []


@pytest.mark.parametrize("method,path,body", [
    ("POST", "/api/sales/quotes/QUO-000001/issue", {}),
    ("POST", "/api/sales/quotes/QUO-000001/response", {"accepted": True}),
    ("POST", "/api/sales/orders/ORD-000001/cancel", {"reason": "x"}),
    ("POST", "/api/sales/charges/CHG-000001/decision", {"approved": True}),
    ("POST", "/api/sales/orders/ORD-000001/payments", {"amount_vnd": 1}),
    ("POST", "/api/warehouse/documents/DOC-000001/post", {}),
    ("POST", "/api/trips/TRP-000001/assignment", {}),
    ("PUT", "/api/admin/users/u/roles", {"roles": ["ADM"]}),
    ("DELETE", "/api/sales/requests/REQ-000001", {}),
])
def test_writes_outside_allowlist_are_blocked(method, path, body):
    with pytest.raises(WriteNotAllowed):
        check_write(method, path, body)


def test_patch_request_only_allows_listed_fields_and_values():
    ok = {"version": 1, "clarification": "Hỏi lại ngày"}
    assert check_write("PATCH", "/api/sales/requests/REQ-000001", ok).retry_safe
    with pytest.raises(WriteNotAllowed):
        check_write("PATCH", "/api/sales/requests/REQ-000001", {**ok, "assigned_to": "sal2"})
    with pytest.raises(WriteNotAllowed):
        check_write("PATCH", "/api/sales/requests/REQ-000001", {**ok, "status": "CLOSED_LOST"})
    with pytest.raises(WriteNotAllowed):
        check_write("PATCH", "/api/sales/requests/REQ-000001", {"clarification": "thiếu version"})
    with pytest.raises(WriteNotAllowed):
        check_write("PATCH", "/api/sales/requests/REQ-000001/../../admin/users", ok)


def test_create_request_is_marked_not_retry_safe():
    body = {"service_type": "TRANSPORT", "contact": {}, "service_data": {}}
    assert check_write("POST", "/api/sales/requests", body).retry_safe is False


def test_allowlist_is_small_and_documented():
    assert len(WRITE_ALLOWLIST) == 2
    assert all(rule.purpose for rule in WRITE_ALLOWLIST)


def test_core_path_encodes_parts():
    assert core_path("/api/sales/requests/{}", "REQ-000001") == "/api/sales/requests/REQ-000001"
    assert core_path("/api/sales/requests/{}", "../admin") == "/api/sales/requests/..%2Fadmin"
    with pytest.raises(ValidationFailed):
        core_path("/api/sales/requests/{}", "")


@pytest.mark.parametrize("path", ["http://evil.test/api/x", "/admin", "/api/../x", "/api//x"])
def test_client_rejects_paths_outside_core_api(path):
    with pytest.raises(ValidationFailed):
        CoreClient._check_path(path)


@pytest.mark.parametrize("path,blocked", [
    ("backend/sales.py", True), ("frontend/src/App.jsx", True), ("tests/test_sales.py", True),
    ("requirements.txt", True), ("requirements-dev.txt", True), ("pytest.ini", True),
    ("ai_service/requirements.txt", False), ("ai_service/tests/test_x.py", False), ("ai_web/src/App.jsx", False),
    ("ai_eval/runner.py", False),
])
def test_ci_guard_protects_stage1_paths(path, blocked):
    import importlib.util

    spec = importlib.util.spec_from_file_location("guard", SERVICE_DIR / "scripts" / "check_core_untouched.py")
    guard = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(guard)
    assert bool(guard.PROTECTED.match(path)) is blocked
