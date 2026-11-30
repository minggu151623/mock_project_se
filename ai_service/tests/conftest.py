"""Test của dịch vụ AI chạy với core thật (bản đang có trên main), không giả lập API của core.

Chỉ test mới được import `backend`, để dựng core trong cùng tiến trình. Code của ai_service thì không.
"""

from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from ai_service.config import Settings
from ai_service.core_client import CircuitBreaker, CoreClient
from ai_service.llm import FakeProvider
from ai_service.main import create_app as create_ai_app
from backend import admin
from backend.db import connect as core_connect
from backend.db import write_tx as core_write_tx
from backend.main import create_app as create_core_app

START = datetime(2026, 12, 1, 0, 0, tzinfo=timezone.utc)
PASSWORD = "Password@123"
USERS = {"sal1": ["SAL"], "sal2": ["SAL"], "mgr1": ["MGR"], "adm1": ["ADM"], "dsp1": ["DSP"]}


class FakeClock:
    def __init__(self, now: datetime):
        self.now = now

    def __call__(self) -> datetime:
        return self.now

    def advance(self, **kwargs) -> None:
        self.now += timedelta(**kwargs)


@pytest.fixture
def clock():
    return FakeClock(START)


@pytest.fixture
def core_http(tmp_path, clock, monkeypatch):
    monkeypatch.delenv("DEV_AUTH", raising=False)  # dùng phiên đăng nhập thật của core
    db = str(tmp_path / "core.sqlite3")
    app = create_core_app(db, files_dir=str(tmp_path / "core_files"), clock=clock)
    conn = core_connect(db)
    with core_write_tx(conn):
        for username, roles in USERS.items():
            admin.create_user(conn, username=username, full_name=username, password=PASSWORD, roles=roles,
                              must_change_password=False, actor="seed", now=clock())
    conn.close()
    with TestClient(app) as client:
        yield client


@pytest.fixture
def core(core_http):
    return CoreClient(core_http, read_retries=2, breaker=CircuitBreaker(5, 30.0), sleep=lambda s: None)


@pytest.fixture
def provider():
    return FakeProvider()


@pytest.fixture
def settings(tmp_path):
    return Settings(env="test", db_path=str(tmp_path / "ai.sqlite3"), files_dir=str(tmp_path / "ai_files"))


@pytest.fixture
def ai_app(settings, core, provider, clock):
    return create_ai_app(settings, core=core, provider=provider, clock=clock)


@pytest.fixture
def ai(ai_app):
    with TestClient(ai_app) as client:
        yield client


@pytest.fixture
def ai_conn(ai_app):
    from ai_service.db import connect

    conn = connect(ai_app.state.settings.db_path)
    yield conn
    conn.close()


@pytest.fixture
def login(core_http):
    tokens = {}

    def _login(username: str) -> dict:
        if username not in tokens:
            r = core_http.post("/api/auth/login", json={"username": username, "password": PASSWORD})
            assert r.status_code == 200, r.text
            tokens[username] = r.json()["token"]
        return {"Authorization": f"Bearer {tokens[username]}"}

    return _login


TRANSPORT_REQUEST = {
    "service_type": "TRANSPORT",
    "contact": {"name": "Công ty Thử Nghiệm", "contact_name": "Nguyễn Minh An",
                "phone": "0908 777 666", "email": "an.nguyen@example.test"},
    "service_data": {
        "pickup_address": "Cảng Cát Lái",
        "delivery_address": "Khu công nghiệp Tân Bình",
        "cargo_description": "Linh kiện máy, 1.200 kg. Liên hệ kho 0912345678",
        "cargo_weight_kg": 1200,
        "planned_pickup_at": "2026-12-02T08:00:00+07:00",
    },
}


@pytest.fixture
def make_request(core_http, login):
    def _make(username: str = "sal1", payload: dict | None = None) -> dict:
        r = core_http.post("/api/sales/requests", headers=login(username), json=payload or TRANSPORT_REQUEST)
        assert r.status_code == 201, r.text
        return r.json()

    return _make
