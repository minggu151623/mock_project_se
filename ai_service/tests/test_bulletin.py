from datetime import date, datetime, timezone

import pytest

from ai_service.analytics import bulletin
from ai_service.analytics.bulletin_worker import BulletinWorker
from ai_service.auth import AIUser
from ai_service.config import Settings
from ai_service.db import connect, init_db
from ai_service.errors import AIUnavailable
from ai_service.tests.conftest import PASSWORD


NOW = datetime(2026, 12, 1, 1, 0, tzinfo=timezone.utc)


class BulletinCore:
    def __init__(self, *, metrics=None, lists=None):
        self.metrics = metrics or {
            "trips_overdue": 1,
            "rentals_overdue": 1,
            "orders_confirmed": 1,
        }
        self.lists = lists or {
            "/api/trips": [
                {"code": "TRP-000001", "order_code": "ORD-000001", "status": "IN_TRANSIT",
                 "committed_end": "2026-12-01T00:00:00Z",
                 "booking": {"driver": {"id": 4, "code": "DRV-000004", "full_name": "Nguyen Van A"}}},
                {"code": "TRP-000002", "order_code": "ORD-000002", "status": "ASSIGNED",
                 "committed_end": None, "booking": {"planned_end": "2026-11-30T00:00:00Z"}},
            ],
            "/api/rentals": [
                {"code": "RNT-000001", "order_code": "ORD-000003", "status": "HANDED_OVER",
                 "booking": {"status": "IN_USE", "planned_end": "2026-12-01T00:00:00Z",
                             "vehicle": {"plate_number": "51A-00001"}}},
            ],
            "/api/sales/orders": [
                {"code": "ORD-000004", "status": "CONFIRMED", "service_type": "TRANSPORT"},
            ],
            "/api/warehouse/lots": [
                {"code": "LOT-000001", "order_code": "ORD-000005", "status": "WAITING_RECEIPT"},
            ],
        }

    def get(self, path, token, params=None):
        if path == "/api/fe2/dashboard":
            return {
                "updated_at": "2026-12-01T01:00:00Z",
                "metrics": [{"metric": key, "value": value} for key, value in self.metrics.items()],
            }
        source = self.lists[path]
        offset = (params or {}).get("offset", 0)
        limit = (params or {}).get("limit", 200)
        return {"items": source[offset:offset + limit], "total": len(source)}


def test_bulletin_uses_core_metrics_and_includes_all_critical_items(ai_conn, monkeypatch):
    monkeypatch.setattr(bulletin, "PAGE_SIZE", 1)
    user = AIUser("mgr1", frozenset({"MGR"}), token="service-token")
    core = BulletinCore()

    saved = bulletin.generate_for_date(ai_conn, core=core, user=user, now=NOW)
    result = bulletin.get(ai_conn, date.fromisoformat(saved["date"]), "mgr1")

    assert result["dashboard_counts"] == {
        "trips_overdue": 1, "rentals_overdue": 1, "orders_confirmed": 1,
    }
    assert result["quality"]["critical_complete"] is True
    assert result["source_counts"] == {
        "trips_overdue": 1, "rentals_overdue": 1, "orders_confirmed": 1,
        "lots_waiting_receipt": 1,
    }
    assert {item["item_code"] for item in result["items"] if item["priority"] == "CRITICAL"} == {
        "TRP-000001", "RNT-000001",
    }
    trip = next(item for item in result["items"] if item["item_code"] == "TRP-000001")
    assert trip["owner_label"] == "Nguyen Van A"
    assert trip["priority"] == "CRITICAL"
    assert all(item["priority"] == "HIGH" for item in result["items"]
               if item["item_code"] in {"ORD-000004", "LOT-000001"})


def test_dashboard_list_mismatch_does_not_publish_incomplete_bulletin(ai_conn):
    user = AIUser("mgr1", frozenset({"MGR"}), token="service-token")
    core = BulletinCore(metrics={"trips_overdue": 2, "rentals_overdue": 1, "orders_confirmed": 1})

    with pytest.raises(AIUnavailable) as exc:
        bulletin.generate_for_date(ai_conn, core=core, user=user, now=NOW)

    assert exc.value.code == "AI_UNAVAILABLE"
    assert exc.value.details["reason"] == "DASHBOARD_LIST_MISMATCH"
    assert ai_conn.execute("SELECT COUNT(*) FROM ai_morning_bulletins").fetchone()[0] == 0


def test_item_view_and_assignment_are_ai_only_and_persist(ai_conn):
    user = AIUser("mgr1", frozenset({"MGR"}), token="service-token")
    saved = bulletin.generate_for_date(ai_conn, core=BulletinCore(), user=user, now=NOW)
    bulletin_date = date.fromisoformat(saved["date"])

    bulletin.set_item_state(
        ai_conn, bulletin_date=bulletin_date, item_code="TRP-000001", username="mgr1", now=NOW,
        viewed=True, assigned_to="sal1", update_viewed=True, update_assignment=True,
    )
    own_view = bulletin.get(ai_conn, bulletin_date, "mgr1")
    other_view = bulletin.get(ai_conn, bulletin_date, "mgr2")
    trip = next(item for item in own_view["items"] if item["item_code"] == "TRP-000001")
    other_trip = next(item for item in other_view["items"] if item["item_code"] == "TRP-000001")

    assert trip["viewed"] is True
    assert trip["assigned_to"] == "sal1"
    assert trip["display_owner"] == "sal1"
    assert other_trip["viewed"] is False
    assert other_trip["assigned_to"] == "sal1"


def test_manual_bulletin_route_is_manager_only(ai, login):
    r = ai.post("/ai/analytics/bulletin/run", headers=login("mgr1"))
    assert r.status_code == 200, r.text
    assert r.json()["bulletin"]["quality"]["critical_complete"] is True

    r = ai.get("/ai/analytics/bulletin", headers=login("sal1"))
    assert r.status_code == 403


def test_worker_reports_missing_service_credentials():
    worker = BulletinWorker(Settings(), core=None)

    assert worker.start() is False
    assert worker.status()["enabled"] is False
    assert worker.status()["run_at"] == "07:00"


def test_worker_queues_daily_run_once(tmp_path, core, core_http, clock):
    from backend import admin
    from backend.db import connect as core_connect, write_tx as core_write_tx

    core_conn = core_connect(core_http.app.state.db_path)
    with core_write_tx(core_conn):
        admin.create_user(core_conn, username="svc_ai_batch", full_name="AI batch",
                          password=PASSWORD, roles=["DSP", "FIN", "WHS"],
                          must_change_password=False, actor="seed", now=clock())
    core_conn.close()
    db_path = str(tmp_path / "ai.sqlite3")
    settings = Settings(
        db_path=db_path, svc_username="svc_ai_batch", svc_password=PASSWORD,
    )
    conn = connect(db_path)
    init_db(conn)
    conn.close()
    worker = BulletinWorker(settings, core)

    worker._run_for_date(date(2026, 12, 1), NOW)
    worker._run_for_date(date(2026, 12, 1), NOW)

    conn = connect(db_path)
    job = conn.execute(
        "SELECT status, attempts, error FROM ai_jobs WHERE kind=? AND job_key=?",
        (bulletin.JOB_KIND, "2026-12-01"),
    ).fetchone()
    assert job["status"] == "DONE", dict(job)
    assert job["attempts"] == 1
    assert conn.execute("SELECT COUNT(*) FROM ai_morning_bulletins").fetchone()[0] == 1
    conn.close()
