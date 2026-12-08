"""WAA-04: phân tích đề nghị thay đổi."""

import pytest

from ai_service.waa import change
from ai_service.waa.change import FEATURE

from .sse import check_progress, stream_post
from .waa_data import CoreData, advance_to, vn


@pytest.fixture
def data(tmp_path, clock, core_http):
    d = CoreData(tmp_path, clock)
    d.user("fin1", ["FIN"])
    yield d
    d.close()


def _analyze(ai, login, user="sal1", **body):
    return ai.post("/ai/waa/changes/analyze", headers=login(user), json=body)


def _out(r):
    assert r.status_code == 200, r.text
    return r.json()["result"]["output"]


def _refs(out):
    return {c["ref"] for c in out["rules"]}


def test_cancel_unstarted_unpaid_order_is_allowed_but_only_mgr_executes(ai, login, data):
    order = data.transport(vn(14), vn(18))
    out = _out(_analyze(ai, login, order_code=order["code"], change_type="CANCEL",
                        description="Khách báo không cần chuyển hàng nữa, muốn hủy."))
    assert out["decision"] == "ALLOWED" and "BR-15" in _refs(out)
    cancel = next(a for a in out["approvals"] if a["action"].startswith("Hủy đơn"))
    assert cancel["role"] == "MGR" and cancel["user_has_role"] is False
    assert out["impacts"]["after_cancel"]["amount_due_vnd"] == 0
    assert out["impacts"]["receivable"]["amount_due_vnd"] == 1_000_000
    # Agent không gọi API ghi nào.
    assert ai.get("/ai/pending-actions", headers=login("sal1")).json()["items"] == []
    order_now = data.conn.execute("SELECT status FROM service_orders WHERE code=?", (order["code"],)).fetchone()
    assert order_now["status"] == "CONFIRMED"


def test_cancel_with_effective_payment_is_blocked(ai, login, data):
    order = data.transport(vn(14), vn(18))
    data.pay(order["code"], 300_000, vn(7), reference="PT-01")
    out = _out(_analyze(ai, login, order_code=order["code"], change_type="CANCEL", description="Khách muốn hủy."))
    assert out["decision"] == "BLOCKED" and {"BR-15", "BR-14"} <= _refs(out)
    assert out["impacts"]["receivable"]["amount_paid_vnd"] == 300_000
    assert any(a["role"] == "FIN" for a in out["approvals"])


def test_cancel_with_pending_charge_is_blocked(ai, login, data):
    order = data.transport(vn(14), vn(18))
    data.charge(order["code"])
    out = _out(_analyze(ai, login, order_code=order["code"], change_type="CANCEL", description="Khách muốn hủy."))
    assert out["decision"] == "BLOCKED" and "BR-13" in _refs(out)
    assert len(out["impacts"]["pending_charges"]) == 1


def test_cancel_after_pickup_needs_exception(ai, login, data, clock):
    order = data.transport(vn(8), vn(12))
    v, d = data.vehicle_driver()
    data.assign(order["operational_code"], v, d, vn(8), vn(12))
    advance_to(clock, vn(8, 30))
    data.pickup(order["operational_code"], vn(8, 10))
    out = _out(_analyze(ai, login, order_code=order["code"], change_type="CANCEL", description="Khách đòi hủy."))
    assert out["decision"] == "NEEDS_EXCEPTION" and "BR-15" in _refs(out)
    assert any(a["role"] == "MGR" and "ngoại lệ" in a["action"] for a in out["approvals"])


def test_completed_or_cancelled_order_is_blocked_for_any_change(ai, login, data):
    order = data.transport(vn(14), vn(18))
    data.cancel(order["code"])
    for ctype in ("CANCEL", "RESCHEDULE", "CHANGE_ADDRESS"):
        out = _out(_analyze(ai, login, order_code=order["code"], change_type=ctype, description="Đổi giúp tôi.",
                            new_start=vn(15).isoformat()))
        assert out["decision"] == "BLOCKED" and "SRS-4.2" in _refs(out)


def test_reschedule_into_conflicting_booking_needs_dispatcher(ai, login, data):
    a = data.transport(vn(9), vn(12))
    b = data.transport(vn(13), vn(16))
    v, d = data.vehicle_driver()
    data.assign(a["operational_code"], v, d, vn(9), vn(12))
    data.assign(b["operational_code"], v, d, vn(13), vn(16))
    out = _out(_analyze(ai, login, order_code=a["code"], change_type="RESCHEDULE",
                        description="Khách xin lùi giờ kết thúc tới 14h.", new_end=vn(14).isoformat()))
    assert out["decision"] == "NEEDS_EXCEPTION" and "BR-09" in _refs(out)
    conflicts = out["impacts"]["schedule"]["conflicts"]
    assert [c["source_code"] for c in conflicts] == [b["operational_code"]]
    ok = _out(_analyze(ai, login, order_code=a["code"], change_type="RESCHEDULE",
                       description="Khách xin lùi giờ kết thúc tới 12h30.", new_end=vn(12, 30).isoformat()))
    assert ok["decision"] == "ALLOWED" and ok["impacts"]["schedule"]["conflicts"] == []
    assert any(x["role"] == "DSP" for x in ok["approvals"])


def test_reschedule_end_before_start_is_blocked(ai, login, data):
    order = data.rental(vn(8, day=2), vn(17, day=2))
    out = _out(_analyze(ai, login, order_code=order["code"], change_type="RESCHEDULE", description="Đổi lịch thuê.",
                        new_start=vn(10, day=2).isoformat(), new_end=vn(9, day=2).isoformat()))
    assert out["decision"] == "BLOCKED" and "BR-07" in _refs(out)


def test_unassigned_rental_reschedule_reports_free_vehicles_from_api(ai, login, data):
    data.vehicle_driver()
    order = data.rental(vn(8, day=2), vn(17, day=2))
    out = _out(_analyze(ai, login, order_code=order["code"], change_type="RESCHEDULE", description="Dời sang ngày 3.",
                        new_start=vn(8, day=3).isoformat(), new_end=vn(17, day=3).isoformat()))
    assert out["decision"] == "ALLOWED" and out["impacts"]["schedule"]["available_vehicles"] == 1


def test_retry_returns_same_result(ai, login, data, ai_conn):
    order = data.transport(vn(14), vn(18))
    body = dict(order_code=order["code"], change_type="CANCEL", description="Khách muốn hủy đơn.")
    first = _analyze(ai, login, **body).json()
    second = _analyze(ai, login, **body).json()
    assert second["reused"] is True and second["result"]["code"] == first["result"]["code"]
    n = ai_conn.execute("SELECT COUNT(*) FROM ai_results WHERE feature=?", (FEATURE,)).fetchone()[0]
    assert n == 1
    # Dữ liệu đơn đổi thì phân tích lại.
    data.pay(order["code"], 100_000, vn(7), reference="PT-09")
    third = _analyze(ai, login, **body).json()
    assert third["reused"] is False and third["result"]["output"]["decision"] == "BLOCKED"


def test_type_detected_from_text_or_asks_sal(ai, login, data):
    order = data.transport(vn(14), vn(18))
    out = _out(_analyze(ai, login, order_code=order["code"], description="Bên em muốn hủy đơn này ạ."))
    assert out["change_type"] == "CANCEL" and out["change"]["parsed"]["grounded"] is True
    vague = _analyze(ai, login, order_code=order["code"], description="Cho tôi hỏi về đơn hàng.")
    assert vague.status_code == 200
    assert vague.json()["need_change_type"] is True and vague.json()["result"] is None


def test_explanation_with_invented_number_is_replaced(ai, login, data, provider):
    order = data.transport(vn(14), vn(18))
    provider.on(FEATURE, lambda call: change.fake_handler(call) if "de_nghi_cua_khach" in call.untrusted
                else {"explanation": "Hủy được, phí hủy 500.000 đồng."})
    out = _out(_analyze(ai, login, order_code=order["code"], change_type="CANCEL", description="Hủy giúp em."))
    assert out["modes"]["explain"] == "RULE" and "500" not in out["explanation"]


def test_result_records_model_version_when_model_was_called(ai, login, data):
    order = data.transport(vn(14), vn(18))
    r = _analyze(ai, login, order_code=order["code"], change_type="CANCEL", description="Khách muốn hủy đơn.")
    versions = r.json()["result"]["versions"]
    assert versions["model"] == "fake-1" and versions["provider"] == "fake"
    assert versions["prompt"] == change.PROMPT_VERSION and versions["rules"] == change.RULE_VERSION


def test_result_has_no_model_version_when_model_unavailable(ai, login, data, provider):
    order = data.transport(vn(14), vn(18))

    def down(call):
        raise RuntimeError("model down")

    provider.on(FEATURE, down)
    r = _analyze(ai, login, order_code=order["code"], change_type="CANCEL", description="Khách muốn hủy đơn.")
    result = r.json()["result"]
    assert result["output"]["modes"]["explain"] == "RULE"
    assert result["versions"] == {"prompt": change.PROMPT_VERSION, "rules": change.RULE_VERSION}


def test_permissions(ai, login, data):
    order = data.transport(vn(14), vn(18))
    assert _analyze(ai, login, "dsp1", order_code=order["code"], change_type="CANCEL",
                    description="Hủy đơn").status_code == 403
    assert _analyze(ai, login, "mgr1", order_code=order["code"], change_type="CANCEL",
                    description="Hủy đơn").json()["result"]["output"]["approvals"][0]["user_has_role"] is True


# ---------- Ma trận trạng thái (không cần core) ----------


def _order(status="CONFIRMED", op_status="UNASSIGNED", st="TRANSPORT", payments=(), charges=()):
    return {"code": "ORD-000001", "service_type": st, "status": status, "operational_code": "TRP-000001",
            "operational_record": {"status": op_status, "first_received_at": None}, "payments": list(payments),
            "charges": list(charges), "balance": {}}


@pytest.mark.parametrize("status,op_status,paid,expected", [
    ("CONFIRMED", "UNASSIGNED", False, "ALLOWED"),
    ("CONFIRMED", "ASSIGNED", False, "ALLOWED"),
    ("CONFIRMED", "ASSIGNED", True, "BLOCKED"),
    ("IN_PROGRESS", "PICKED_UP", False, "NEEDS_EXCEPTION"),
    ("IN_PROGRESS", "IN_TRANSIT", True, "BLOCKED"),
    ("COMPLETED", "COMPLETED", False, "BLOCKED"),
    ("CANCELLED", "CANCELLED", False, "BLOCKED"),
])
def test_cancel_matrix_never_lets_br15_violation_through(status, op_status, paid, expected):
    pay = [{"code": "PAY-1", "status": "POSTED", "reversal_of": None}] if paid else []
    ev = change.evaluate(_order(status, op_status, payments=pay), {"change_type": "CANCEL"}, None)
    assert ev["decision"] == expected


def test_reversed_payment_does_not_block_cancel():
    pays = [{"code": "PAY-1", "status": "REVERSED", "reversal_of": None},
            {"code": "PAY-2", "status": "POSTED", "reversal_of": "PAY-1"}]
    assert change.evaluate(_order(payments=pays), {"change_type": "CANCEL"}, None)["decision"] == "ALLOWED"


# ---------- Hàm kiểm BR-15 dùng chung (cho OKA-04 và các tính năng khác) ----------


@pytest.mark.parametrize("status,op_status,paid,charge,expected", [
    ("CONFIRMED", "UNASSIGNED", False, None, True),
    ("CONFIRMED", "ASSIGNED", True, None, False),
    ("CONFIRMED", "ASSIGNED", False, "PENDING", False),
    ("CONFIRMED", "ASSIGNED", False, "REJECTED", True),
    ("IN_PROGRESS", "PICKED_UP", False, None, False),
    ("COMPLETED", "COMPLETED", False, None, False),
    ("CANCELLED", "CANCELLED", False, None, False),
])
def test_cancel_eligibility_agrees_with_waa04_matrix(status, op_status, paid, charge, expected):
    pay = [{"code": "PAY-1", "status": "POSTED", "reversal_of": None}] if paid else []
    charges = [{"code": "CHG-1", "status": charge}] if charge else []
    order = _order(status, op_status, payments=pay, charges=charges)
    got = change.cancel_eligibility(order)
    assert got["can_cancel"] is expected
    assert got["decision"] == change.evaluate(order, {"change_type": "CANCEL"}, None)["decision"]
    if not expected:
        assert got["reasons"] and set(got["rules"]) & {"BR-15", "BR-13", "SRS-4.2"}


def test_cancel_eligibility_on_real_order_matches_analysis(ai, login, data, core_http):
    order = data.transport(vn(14), vn(18))
    data.pay(order["code"], 100_000, vn(7, 30))
    detail = core_http.get(f"/api/sales/orders/{order['code']}", headers=login("sal1")).json()
    got = change.cancel_eligibility(detail)
    analysis = _out(_analyze(ai, login, order_code=order["code"], change_type="CANCEL", description="Khách hủy."))
    assert got["can_cancel"] is False and got["decision"] == analysis["decision"] == "BLOCKED"


def test_stream_reports_steps_and_reused_result_has_no_agent_run(ai, login, data):
    order = data.transport(vn(14), vn(18))
    body = {"order_code": order["code"], "change_type": "CANCEL", "description": "Khách muốn hủy."}
    status, events = stream_post(ai, "/ai/waa/changes/analyze/stream", login("sal1"), body)
    assert status == 200
    check_progress(events, "NEED_USER")
    first = events[-1]["data"]["result"]
    _, again = stream_post(ai, "/ai/waa/changes/analyze/stream", login("sal1"), body)
    # Cùng đầu vào và cùng phiên bản đơn: dùng lại kết quả, Agent không chạy nên chỉ có sự kiện result.
    assert [e["type"] for e in again] == ["result"] and again[0]["data"]["reused"] is True
    assert again[0]["data"]["result"]["code"] == first["code"]
