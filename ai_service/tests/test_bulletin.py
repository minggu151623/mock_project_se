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
            "/api/fe2/schedule": [],
            "/api/fe2/dashboard/receivables_balance": [],
        }

    def get(self, path, token, params=None):
        if path == "/api/fe2/dashboard":
            return {
                "updated_at": "2026-12-01T01:00:00Z",
                "metrics": [{"metric": key, "value": value} for key, value in self.metrics.items()],
            }
        if path.startswith("/api/trips/"):
            return {"incidents": [], "delivery_evidence": []}
        if path.startswith("/api/warehouse/lots/") and path.endswith("/documents"):
            return {"items": []}
        source = self.lists[path]
        if (params or {}).get("status"):
            source = [row for row in source if row.get("status") == params["status"]]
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
    assert result["source_counts"]["trip"] == 2
    assert result["source_counts"]["rental"] == 1
    assert {item["item_code"] for item in result["items"] if item["priority"] == "CRITICAL"} == {
        "TRP-000001", "RNT-000001",
    }
    trip = next(item for item in result["items"] if item["item_code"] == "TRP-000001")
    assert trip["owner_label"] == "Nguyen Van A"
    assert trip["details"]["rule_code"] == "TRIP_OVERDUE"
    assert trip["priority"] == "CRITICAL"
    assert all(item["priority"] == "HIGH" for item in result["items"]
               if item["item_code"] in {"ORD-000004", "LOT-000001"})


def test_dashboard_list_mismatch_marks_source_missing(ai_conn):
    user = AIUser("mgr1", frozenset({"MGR"}), token="service-token")
    core = BulletinCore(metrics={"trips_overdue": 2, "rentals_overdue": 1, "orders_confirmed": 1})

    result = bulletin.generate_for_date(ai_conn, core=core, user=user, now=NOW)
    assert "TRIP" in result["quality"]["missing_sources"]
    assert result["quality"]["critical_complete"] is False
    assert any(item["source_type"] == "RENTAL" for item in result["items"])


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


def test_ten_day_simulation_keeps_every_prelabelled_critical_item():
    """Synthetic ten-day regression; this is not an operational pilot."""
    from datetime import timedelta

    class TenDayCore(BulletinCore):
        def get(self, path, token, params=None):
            if path.startswith("/api/trips/TRP-0000") and path.count("/") == 3:
                code = path.rsplit("/", 1)[1]
                if code in self.incident_codes:
                    return {"incidents": [{"code": "INC-000001", "status": "OPEN"}],
                            "delivery_evidence": []}
                if code in self.evidence_codes:
                    return {"incidents": [], "delivery_evidence": []}
            return super().get(path, token, params)

    user = AIUser("mgr1", frozenset({"MGR"}), token="service-token")
    for day in range(10):
        at = NOW + timedelta(days=day)
        trip_code = f"TRP-{day + 1:06d}"
        rental_code = f"RNT-{day + 1:06d}"
        core = TenDayCore(metrics={"trips_overdue": 1, "rentals_overdue": 1, "orders_confirmed": 0})
        incident_trip = f"TRP-{day + 21:06d}"
        evidence_trip = f"TRP-{day + 41:06d}"
        core.incident_codes = {incident_trip}
        core.evidence_codes = {evidence_trip}
        core.lists["/api/trips"] = [
            {"code": trip_code, "status": "IN_TRANSIT",
             "committed_end": (at - timedelta(hours=1)).isoformat(), "booking": {}},
            {"code": incident_trip, "status": "UNASSIGNED"},
            {"code": evidence_trip, "status": "DELIVERED"},
        ]
        core.lists["/api/rentals"] = [{"code": rental_code, "status": "HANDED_OVER",
            "booking": {"status": "IN_USE", "planned_end": (at - timedelta(hours=1)).isoformat()}}]
        core.lists["/api/sales/orders"] = []
        result = bulletin.collect(core, user, now=at)
        critical = {item["item_code"] for item in result["items"] if item["priority"] == "CRITICAL"}
        assert critical == {trip_code, rental_code, f"INC:{incident_trip}", f"EVD:{evidence_trip}"}, day
        assert result["quality"]["critical_complete"], day


def test_source_failure_keeps_healthy_items_and_filter_is_applied():
    user = AIUser("mgr1", frozenset({"MGR"}), token="service-token")
    core = BulletinCore()
    del core.lists["/api/warehouse/lots"]
    result = bulletin.collect(core, user, now=NOW)
    assert "WAREHOUSE" in result["quality"]["missing_sources"]
    assert {item["item_code"] for item in result["items"] if item["priority"] == "CRITICAL"} == {
        "TRP-000001", "RNT-000001"}
    filtered = bulletin.collect(core, user, now=NOW, source_types=["RENTAL"], min_priority="CRITICAL")
    assert {item["item_code"] for item in filtered["items"]} == {"RNT-000001"}
    assert filtered["quality"]["missing_sources"] == []


def test_due_today_receivable_and_outbound_lot_use_core_values():
    class DetailedCore(BulletinCore):
        def get(self, path, token, params=None):
            if path == "/api/warehouse/lots/LOT-000002":
                return {"expected_out_at": "2026-12-01T04:00:00Z"}
            return super().get(path, token, params)

    core = DetailedCore()
    core.lists["/api/warehouse/lots"].append({"code": "LOT-000002", "status": "IN_STORAGE",
                                                 "on_hand_by_unit": {"PALLET": 2}})
    core.lists["/api/fe2/dashboard/receivables_balance"] = [
        {"code": "ORD-000010", "status": "CONFIRMED", "payment_due_date": "2026-12-01",
         "amount_vnd": 300000}]
    user = AIUser("mgr1", frozenset({"MGR"}), token="service-token")
    result = bulletin.collect(core, user, now=NOW, source_types=["WAREHOUSE", "RECEIVABLE"])
    rules = {item["item_code"]: item["details"]["rule_code"] for item in result["items"]}
    assert rules["LOT-000002"] == "LOT_OUTBOUND_TODAY"
    assert rules["ORD-000010"] == "RECEIVABLE_DUE_TODAY"
    assert result["quality"]["missing_sources"] == []


def test_agreed_incident_document_and_24_hour_rules():
    class RuleCore(BulletinCore):
        def get(self, path, token, params=None):
            if path == "/api/trips/TRP-000003":
                return {"incidents": [{"code": "INC-000001", "status": "OPEN"},
                                      {"code": "INC-000002", "status": "OPEN"}],
                        "delivery_evidence": []}
            if path == "/api/trips/TRP-000004":
                return {"incidents": [], "delivery_evidence": []}
            if path == "/api/warehouse/lots/LOT-000001/documents":
                return {"items": [{"code": "DOC-000001", "status": "DRAFT"}]}
            return super().get(path, token, params)

    core = RuleCore()
    core.lists["/api/trips"] += [
        {"code": "TRP-000003", "status": "UNASSIGNED", "committed_end": "2026-12-02T00:00:00Z"},
        {"code": "TRP-000004", "status": "DELIVERED"},
    ]
    core.lists["/api/rentals"].append({"code": "RNT-000002", "status": "UNASSIGNED",
                                        "requested_start": "2026-12-01T12:00:00Z"})
    user = AIUser("mgr1", frozenset({"MGR"}), token="service-token")
    result = bulletin.collect(core, user, now=NOW)
    by_code = {item["item_code"]: item for item in result["items"]}
    assert by_code["INC:TRP-000003"]["priority"] == "CRITICAL"
    assert by_code["INC:TRP-000003"]["details"]["incident_codes"] == ["INC-000001", "INC-000002"]
    assert by_code["EVD:TRP-000004"]["priority"] == "CRITICAL"
    assert by_code["DOC:LOT-000001"]["priority"] == "HIGH"
    assert by_code["RISK:TRP-000003"]["priority"] == "HIGH"
    assert by_code["RISK:RNT-000002"]["priority"] == "HIGH"
    critical_only = bulletin.collect(core, user, now=NOW, min_priority="CRITICAL")
    assert all(item["priority"] == "CRITICAL" for item in critical_only["items"])
    assert critical_only["quality"]["missing_sources"] == []


def test_prefixed_alert_can_be_viewed_and_assigned_through_manager_api(ai, ai_conn, login):
    class IncidentCore(BulletinCore):
        def get(self, path, token, params=None):
            if path == "/api/trips/TRP-000003":
                return {"incidents": [{"code": "INC-000001", "status": "OPEN"}],
                        "delivery_evidence": []}
            return super().get(path, token, params)

    core = IncidentCore()
    core.lists["/api/trips"].append({"code": "TRP-000003", "status": "DELIVERED"})
    user = AIUser("mgr1", frozenset({"MGR"}), token="service-token")
    bulletin.generate_for_date(ai_conn, core=core, user=user, now=NOW)
    path = "/ai/analytics/bulletin/2026-12-01/items/INC%3ATRP-000003"
    response = ai.patch(path, headers=login("mgr1"),
                        json={"viewed": True, "assigned_to": "dsp1"})
    assert response.status_code == 200, response.text
    item = next(item for item in response.json()["bulletin"]["items"]
                if item["item_code"] == "INC:TRP-000003")
    assert item["viewed"] is True and item["assigned_to"] == "dsp1"
    assert ai.patch(path, headers=login("sal1"), json={"viewed": True}).status_code == 403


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
