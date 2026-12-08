"""WAA-05: đối soát cuối ngày."""

import sqlite3

import pytest

from ai_service.waa import reconcile
from ai_service.waa.reconcile import FEATURE

from .sse import check_progress, stream_post
from .waa_data import CoreData, advance_to, vn


@pytest.fixture
def day(tmp_path, clock, core_http):
    """Một ngày có đủ loại ngoại lệ. Clock bắt đầu 07:00 ngày 01/12 (giờ VN)."""
    data = CoreData(tmp_path, clock)
    data.user("whs1", ["WHS"])
    data.user("fin1", ["FIN"])
    t1 = data.transport(vn(9), vn(12))
    v, d = data.vehicle_driver()
    data.assign(t1["operational_code"], v, d, vn(9), vn(12))
    rental = data.rental(vn(8, day=2), vn(17, day=2))
    lot_order = data.warehouse(vn(10), vn(9, day=5))
    data.new_request()
    advance_to(clock, vn(13))
    inc = data.incident(t1["operational_code"], vn(11))
    data.draft_receipt(lot_order["operational_code"], vn(12))
    pay = data.pay(t1["code"], 200_000, vn(12, 30))  # tiền mặt, chưa ghi số phiếu thu
    dup1 = data.pay(t1["code"], 100_000, vn(12, 31), reference="FT-777", method="BANK_TRANSFER")
    dup2 = data.pay(lot_order["code"], 100_000, vn(12, 32), reference="ft-777", method="BANK_TRANSFER")
    charge = data.charge(rental["code"])
    yield {"data": data, "trip": t1["operational_code"], "trip_order": t1["code"], "incident": inc,
           "rental": rental["operational_code"], "lot": lot_order["operational_code"], "payment": pay["code"], "dups": (dup1["code"], dup2["code"]),
           "charge": charge["code"]}
    data.close()


def _run(ai, login, user):
    r = ai.post("/ai/waa/reconcile/run", headers=login(user))
    assert r.status_code == 200, r.text
    return r.json()


def _by_rule(issues):
    return {(i["rule_code"], i["ref_code"]): i for i in issues["items"]}


def test_mgr_run_finds_every_exception_type(ai, login, day):
    out = _run(ai, login, "mgr1")
    found = _by_rule(out["issues"])
    expected = {
        ("TRIP_OVERDUE", day["trip"]), ("TRIP_OPEN_INCIDENT", day["trip"]),
        ("RENTAL_UNASSIGNED_START_SOON", day["rental"]), ("LOT_RECEIPT_OVERDUE", day["lot"]),
        ("LOT_DRAFT_DOCUMENT", day["lot"]), ("PAYMENT_MISSING_REFERENCE", day["payment"]),
        ("CHARGE_PENDING_APPROVAL", day["charge"]),
        ("PAYMENT_DUPLICATE_REFERENCE", day["dups"][0]), ("PAYMENT_DUPLICATE_REFERENCE", day["dups"][1]),
    }
    assert expected <= set(found), sorted(set(found))
    assert any(rule == "REQUEST_UNASSIGNED" for rule, _ in found)
    run = out["run"]
    assert run["status"] == "COMPLETE" and run["rule_version"] == reconcile.RULE_VERSION
    assert all(s["status"] == "OK" for s in run["sources"].values()), run["sources"]
    assert run["counts"]["TRIP_OVERDUE"] == 1
    assert run["summary"]["mode"] == "AI"
    issue = found[("TRIP_OVERDUE", day["trip"])]
    assert issue["owner_role"] == "DSP" and issue["blocks_close"] is True
    assert issue["screen"] == {"path": "/app/van-tai", "label": "Vận tải", "ref": day["trip"]}
    assert out["issues"]["summary"]["day_can_close"] is False
    # Agent chỉ đọc: không tạo đề xuất ghi nào.
    assert ai.get("/ai/pending-actions", headers=login("mgr1")).json()["items"] == []


def test_rerun_does_not_duplicate_issues(ai, login, day, ai_conn):
    first = _by_rule(_run(ai, login, "mgr1")["issues"])
    second_out = _run(ai, login, "mgr1")
    second = _by_rule(second_out["issues"])
    assert {k: v["code"] for k, v in first.items()} == {k: v["code"] for k, v in second.items()}
    assert ai_conn.execute("SELECT COUNT(*) FROM waa_recon_issues").fetchone()[0] == len(first)
    detected = ai_conn.execute("SELECT COUNT(*) FROM waa_recon_issue_events WHERE action='DETECTED'").fetchone()[0]
    assert detected == len(first)
    runs = ai.get("/ai/waa/reconcile/runs", headers=login("mgr1")).json()["items"]
    assert len(runs) == 2 and runs[0]["code"] == second_out["run"]["code"]


def test_owner_closes_item_and_rerun_reopens_if_still_detected(ai, login, day):
    issue = _by_rule(_run(ai, login, "mgr1")["issues"])[("TRIP_OVERDUE", day["trip"])]
    bad = ai.post(f"/ai/waa/reconcile/issues/{issue['code']}/close", headers=login("dsp1"),
                  json={"status": "NOT_AN_ISSUE", "version": issue["version"]})
    assert bad.status_code == 422 and bad.json()["error"]["details"]["field"] == "note"
    stale = ai.post(f"/ai/waa/reconcile/issues/{issue['code']}/close", headers=login("dsp1"),
                    json={"status": "DONE", "version": issue["version"] + 5})
    assert stale.status_code == 409 and stale.json()["error"]["code"] == "VERSION_CONFLICT"
    closed = ai.post(f"/ai/waa/reconcile/issues/{issue['code']}/close", headers=login("dsp1"),
                     json={"status": "DONE", "note": "Đã gọi tài xế", "version": issue["version"]})
    assert closed.status_code == 200, closed.text
    assert closed.json()["status"] == "DONE" and closed.json()["closed_by"] == "dsp1"
    again = _by_rule(_run(ai, login, "dsp1")["issues"])[("TRIP_OVERDUE", day["trip"])]
    assert again["status"] == "OPEN" and again["code"] == issue["code"]
    events = ai.get(f"/ai/waa/reconcile/issues/{issue['code']}", headers=login("dsp1")).json()["events"]
    assert [e["action"] for e in events] == ["DETECTED", "CLOSED", "REOPENED"]


def test_fixed_in_source_is_cleared_on_rerun(ai, login, day, clock):
    issue = _by_rule(_run(ai, login, "dsp1")["issues"])[("TRIP_OPEN_INCIDENT", day["trip"])]
    day["data"].resolve(day["incident"], vn(12, 45))
    after = _by_rule(_run(ai, login, "dsp1")["issues"])[("TRIP_OPEN_INCIDENT", day["trip"])]
    assert after["code"] == issue["code"] and after["status"] == "CLEARED"


def test_each_role_only_scans_and_sees_its_scope(ai, login, day):
    out = _run(ai, login, "dsp1")
    sources = out["run"]["sources"]
    assert sources["finance"]["status"] == "OUT_OF_SCOPE" and sources["approvals"]["status"] == "OUT_OF_SCOPE"
    assert sources["transport"]["status"] == "OK"
    assert {i["owner_role"] for i in out["issues"]["items"]} <= {"DSP"}
    # FIN chạy riêng phần tài chính; FIN không thấy việc của DSP.
    fin = _run(ai, login, "fin1")
    assert fin["run"]["sources"]["transport"]["status"] == "OUT_OF_SCOPE"
    fin_rules = {i["rule_code"] for i in fin["issues"]["items"]}
    assert "PAYMENT_MISSING_REFERENCE" in fin_rules and not any(r.startswith("TRIP_") for r in fin_rules)
    pay_issue = next(i for i in fin["issues"]["items"] if i["rule_code"] == "PAYMENT_MISSING_REFERENCE")
    hidden = ai.get(f"/ai/waa/reconcile/issues/{pay_issue['code']}", headers=login("dsp1"))
    assert hidden.status_code == 404
    denied = ai.post(f"/ai/waa/reconcile/issues/{pay_issue['code']}/close", headers=login("dsp1"),
                     json={"status": "DONE", "version": pay_issue["version"]})
    assert denied.status_code == 404
    # Lần chạy của DSP không được xóa ngoại lệ tài chính mà DSP không quét.
    assert _by_rule(ai.get("/ai/waa/reconcile/issues", headers=login("fin1")).json())[
        ("PAYMENT_MISSING_REFERENCE", day["payment"])]["status"] == "OPEN"


def test_runs_of_other_users_are_private_except_for_mgr(ai, login, day):
    run = _run(ai, login, "dsp1")["run"]
    assert ai.get(f"/ai/waa/reconcile/runs/{run['code']}", headers=login("fin1")).status_code == 404
    assert ai.get(f"/ai/waa/reconcile/runs/{run['code']}", headers=login("mgr1")).status_code == 200


def test_role_without_feature_and_kill_switch(ai, login, day):
    assert ai.post("/ai/waa/reconcile/run", headers=login("adm1")).status_code == 403
    off = ai.put(f"/ai/admin/features/{FEATURE}", headers=login("adm1"),
                 json={"enabled": False, "reason": "Tạm dừng để kiểm tra"})
    assert off.status_code == 200, off.text
    r = ai.post("/ai/waa/reconcile/run", headers=login("mgr1"))
    assert r.status_code == 503 and r.json()["error"]["code"] == "AI_FEATURE_DISABLED"


def test_ungrounded_summary_falls_back_to_rule_template(ai, login, day, provider):
    provider.on(FEATURE, lambda call: {"summary": "Có 999 lỗi do tài xế, cam kết xử lý xong trong hôm nay.",
                                       "groups": []})
    summary = _run(ai, login, "mgr1")["run"]["summary"]
    assert summary["mode"] == "RULE" and summary["ai_error"] == "UNGROUNDED_OUTPUT"
    assert "999" not in summary["summary"]


def test_model_down_still_gives_numbers(ai, login, day, provider):
    def boom(call):
        raise RuntimeError("provider down")
    provider.on(FEATURE, boom)
    out = _run(ai, login, "mgr1")
    assert out["run"]["summary"]["mode"] == "RULE"
    assert out["run"]["counts"]["TRIP_OVERDUE"] == 1


def test_snapshot_and_history_are_append_only(ai, login, day, ai_conn):
    _run(ai, login, "mgr1")
    with pytest.raises(sqlite3.DatabaseError):
        ai_conn.execute("UPDATE waa_recon_runs SET status='COMPLETE'")
    with pytest.raises(sqlite3.DatabaseError):
        ai_conn.execute("DELETE FROM waa_recon_issue_events")
    with pytest.raises(sqlite3.IntegrityError):
        ai_conn.execute("INSERT INTO waa_recon_issues(code, business_date, rule_code, ref_code, owner_role, severity, "
                        "blocks_close, title, detail_json, screen, first_run_code, last_run_code, last_seen_at) "
                        "SELECT 'RCI-999999', business_date, rule_code, ref_code, owner_role, severity, blocks_close, "
                        "title, detail_json, screen, first_run_code, last_run_code, last_seen_at "
                        "FROM waa_recon_issues LIMIT 1")


# ---------- Rule thuần ----------


def test_delivered_trip_without_evidence_blocks_close():
    from datetime import datetime, timezone
    now = datetime(2026, 12, 1, 10, tzinfo=timezone.utc)
    trips = [{"code": "TRP-000001", "status": "DELIVERED", "overdue": False, "committed_end": None}]
    found = reconcile.transport_findings(trips, {"TRP-000001": {"delivery_evidence": [], "open_incidents": 0}}, now)
    assert {f["rule_code"] for f in found} == {"TRIP_DELIVERED_NO_EVIDENCE", "TRIP_DELIVERED_NOT_COMPLETED"}
    ok = reconcile.transport_findings(trips, {"TRP-000001": {"delivery_evidence": [{"code": "ATT-1"}]}}, now)
    assert {f["rule_code"] for f in ok} == {"TRIP_DELIVERED_NOT_COMPLETED"}


def test_stock_line_must_match_posted_documents():
    good = {"received": 10, "issued": 4, "receipt_corrections": 1, "issue_corrections": 2, "on_hand": 7}
    assert reconcile.line_mismatch(good) is False
    assert reconcile.line_mismatch({**good, "on_hand": 8}) is True


def test_payment_reference_rules():
    payments = [
        {"code": "PAY-1", "order_code": "ORD-1", "method": "CASH", "reference": "", "reversal_of": None},
        {"code": "PAY-2", "order_code": "ORD-1", "method": "BANK_TRANSFER", "reference": "FT123", "reversal_of": None},
        {"code": "PAY-3", "order_code": "ORD-2", "method": "BANK_TRANSFER", "reference": "ft123 ", "reversal_of": None},
        {"code": "PAY-4", "order_code": "ORD-3", "method": "CASH", "reference": None, "reversal_of": "PAY-9"},
        {"code": "PAY-5", "order_code": "ORD-4", "method": "CASH", "reference": "PT-1", "reversal_of": None},
        {"code": "PAY-6", "order_code": "ORD-5", "method": "CASH", "reference": "", "reversal_of": None,
         "status": "REVERSED"},
    ]
    found = {(f["rule_code"], f["ref_code"]) for f in reconcile.payment_findings(payments)}
    assert found == {("PAYMENT_MISSING_REFERENCE", "PAY-1"), ("PAYMENT_DUPLICATE_REFERENCE", "PAY-2"),
                     ("PAYMENT_DUPLICATE_REFERENCE", "PAY-3")}


def test_source_error_marks_run_partial_instead_of_failing():
    from types import SimpleNamespace
    from datetime import datetime, timezone

    from ai_service.errors import CoreUnavailable

    class DownCore:
        def get(self, *a, **k):
            raise CoreUnavailable("TIMEOUT")

    ctx = SimpleNamespace(core=DownCore(), user=SimpleNamespace(token="t", roles=frozenset({"DSP"})),
                          now=datetime(2026, 12, 1, tzinfo=timezone.utc))
    out = reconcile._scan_transport(ctx, reconcile.NoArgs())
    assert out["status"] == "ERROR" and out["error"] == "CORE_UNAVAILABLE" and out["findings"] == []


def test_stream_reports_steps_and_returns_run_with_issues(ai, login, day):
    status, events = stream_post(ai, "/ai/waa/reconcile/run/stream", login("mgr1"))
    assert status == 200
    tools = check_progress(events, "DONE")
    out = events[-1]["data"]
    assert out["run"]["trace_code"] == events[0]["trace_code"] and out["issues"]["items"] and tools
    assert ("TRIP_OVERDUE", day["trip"]) in _by_rule(out["issues"])
