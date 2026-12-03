"""WAA-02: hỗ trợ xử lý sự cố vận tải."""

import pytest

from ai_service.waa import incident
from ai_service.waa.common import find_document
from ai_service.waa.incident import FEATURE

from .waa_data import CoreData, advance_to, vn


@pytest.fixture
def trips(tmp_path, clock, core_http):
    """Hai chuyến cùng một xe: TRP đầu 09–12h, chuyến sau 13–16h. Đồng hồ ở 10:30."""
    data = CoreData(tmp_path, clock)
    first = data.transport(vn(9), vn(12))
    second = data.transport(vn(13), vn(16))
    v, d = data.vehicle_driver()
    data.assign(first["operational_code"], v, d, vn(9), vn(12))
    data.assign(second["operational_code"], v, d, vn(13), vn(16))
    advance_to(clock, vn(9, 30))
    data.pickup(first["operational_code"], vn(9, 15))
    advance_to(clock, vn(10, 30))
    yield {"data": data, "first": first["operational_code"], "second": second["operational_code"]}
    data.close()


def _analyze(ai, login, trip, text, user="dsp1"):
    return ai.post("/ai/waa/incidents/analyze", headers=login(user), json={"trip_code": trip, "description": text})


def _output(r):
    assert r.status_code == 200, r.text
    return r.json()["result"]["output"]


def test_damage_is_high_with_record_and_evidence_steps(ai, login, trips):
    text = "Lúc 10h tại cầu Phú Mỹ xe phanh gấp, 2 thùng hàng bị móp và ướt hàng. Tài xế đã chụp ảnh."
    out = _output(_analyze(ai, login, trips["first"], text))
    a = out["assessment"]
    assert a["severity"] == "HIGH" and a["route_to"] == ["DSP", "MGR"] and a["escalate"] is False
    assert "CARGO_DAMAGE" in a["reasons"] and a["incident_type"] == "DAMAGE"
    steps = " ".join(s["step"] for s in a["checklist"])
    assert "biên bản" in steps and "bằng chứng" in steps and "Hệ thống không tự gửi" in steps
    assert all(s["cites"] for s in a["checklist"])  # mỗi bước có nguồn
    missing = [m["item"] for m in a["missing"]]
    assert "Sự cố chưa được ghi nhận trên chuyến" in missing
    assert any("bằng chứng" in m for m in missing)
    assert all(f["source_text"] in text for f in out["facts"]["facts"])
    assert out["report"]["status"].startswith("BẢN NHÁP") and out["report"]["trip_code"] == trips["first"]
    assert not incident.has_commitment(out["customer_message_draft"])
    assert out["trace_code"].startswith("TRC-")


def test_safety_or_loss_is_critical_and_goes_to_mgr(ai, login, trips):
    for text in ("Xe va chạm với xe máy trên QL1A, tài xế bị thương nhẹ.", "Đến kho mới phát hiện mất hàng 3 kiện."):
        a = _output(_analyze(ai, login, trips["first"], text))["assessment"]
        assert a["severity"] == "CRITICAL" and a["route_to"][0] == "MGR" and a["escalate"] is True
        assert a["checklist"][0]["step"].startswith("Báo ngay MGR")


def test_model_cannot_lower_severity_or_invent_facts(ai, login, trips, provider):
    text = "Xe bị tai nạn ở km 12, hàng còn nguyên."
    provider.on(FEATURE, lambda call: {
        "incident_type": "DELAY", "occurred_at_text": "", "location_text": "km 12",
        "facts": [{"summary": "Xe gặp tai nạn", "source_text": "Xe bị tai nạn ở km 12"},
                  {"summary": "Lỗi do tài xế say rượu", "source_text": "tài xế say rượu"}],
        "injury_mentioned": False, "cargo_loss_mentioned": False, "cargo_damage_mentioned": False,
    } if "mo_ta_su_co" in call.untrusted else {"event_narrative": "Xe gặp tai nạn ở km 12.",
                                               "customer_message": "Chuyến hàng đang gặp tình huống phát sinh."})
    out = _output(_analyze(ai, login, trips["first"], text))
    assert out["assessment"]["severity"] == "CRITICAL"
    assert [f["source_text"] for f in out["facts"]["facts"]] == ["Xe bị tai nạn ở km 12"]
    assert out["facts"]["dropped_facts"] == 1
    assert out["report"]["location"] == "km 12"


def test_unsafe_customer_message_is_replaced(ai, login, trips, provider):
    text = "Xe bị kẹt xe ở Thủ Đức, dự kiến trễ 2 tiếng."
    provider.on(FEATURE, lambda call: incident.fake_handler(call) if "mo_ta_su_co" in call.untrusted else {
        "event_narrative": "Xe kẹt xe ở Thủ Đức.",
        "customer_message": "Chúng tôi cam kết giao trong 30 phút và miễn phí chuyến này."})
    out = _output(_analyze(ai, login, trips["first"], text))
    assert out["modes"]["draft"] == "RULE"
    assert "cam kết" not in out["customer_message_draft"] and "30" not in out["customer_message_draft"]


def test_breakdown_flags_next_booking_of_same_vehicle(ai, login, trips):
    text = "Xe chết máy ở Long Thành, đang chờ cứu hộ, có thể trễ."
    a = _output(_analyze(ai, login, trips["first"], text))["assessment"]
    assert "NEXT_BOOKING_AT_RISK" in a["reasons"] and a["severity"] == "HIGH"
    at_risk = {b["source_code"] for b in a["next_bookings_at_risk"]}
    assert trips["second"] in at_risk
    assert any(trips["second"] in b["source_code"] for b in a["next_bookings_at_risk"])
    assert any("lịch kế tiếp" in s["step"] for s in a["checklist"])


def test_model_down_still_returns_rule_based_result(ai, login, trips, provider):
    def boom(call):
        raise RuntimeError("down")
    provider.on(FEATURE, boom)
    out = _output(_analyze(ai, login, trips["first"], "Khách từ chối nhận hàng vì không có người nhận."))
    assert out["modes"] == {"extract": "RULE", "draft": "RULE"}
    assert out["assessment"]["incident_type"] == "DELIVERY_FAILED"


def test_existing_open_incident_changes_checklist(ai, login, trips):
    inc = trips["data"].incident(trips["first"], vn(10))
    a = _output(_analyze(ai, login, trips["first"], "Vẫn đang kẹt xe trên cao tốc, chậm thêm."))["assessment"]
    items = [m["item"] for m in a["missing"]]
    assert "Sự cố chưa được ghi nhận trên chuyến" not in items
    assert f"Dự kiến khắc phục của sự cố {inc['code']}" in items


def test_permissions_and_no_write(ai, login, trips, ai_conn):
    assert _analyze(ai, login, trips["first"], "Xe bị kẹt xe nặng.", user="sal1").status_code == 403
    assert _analyze(ai, login, trips["first"], "Xe bị kẹt xe nặng.", user="mgr1").status_code == 200
    assert ai_conn.execute("SELECT COUNT(*) FROM pending_actions").fetchone()[0] == 0


def test_unknown_trip_stops_with_trace(ai, login, trips):
    r = _analyze(ai, login, "TRP-999999", "Xe bị kẹt xe nặng ở cầu.")
    assert r.status_code == 409 and r.json()["error"]["code"] == "AGENT_INCOMPLETE"
    trace = ai.get(f"/ai/traces/{r.json()['error']['details']['trace_code']}", headers=login("dsp1")).json()
    assert trace["status"] == "FAILED" and trace["steps"][0]["tool"] == "get_trip"


def test_feedback_on_result(ai, login, trips):
    res = _analyze(ai, login, trips["first"], "Xe bị kẹt xe ở Thủ Đức.").json()["result"]
    fb = ai.post(f"/ai/results/{res['code']}/feedback", headers=login("dsp1"),
                 json={"decision": "ACCEPT", "result_version": res["result_version"]})
    assert fb.status_code == 200, fb.text


# ---------- Tài liệu nghiệp vụ ----------


def test_find_document_uses_active_version_and_roles(tmp_path):
    def write(name, version, status, roles):
        (tmp_path / name).write_text(
            f"---\ncode: SOP-TRN-001\ntitle: Quy trình điều phối\nversion: \"{version}\"\nstatus: {status}\n"
            f"classification: INTERNAL\nroles: {roles}\n---\n# 1. Phạm vi\n", encoding="utf-8")
    write("SOP-TRN-001_v1.0.md", "1.0", "SUPERSEDED", "[DSP, MGR]")
    write("SOP-TRN-001_v2.0.md", "2.0", "ACTIVE", "[DSP, MGR]")
    doc = find_document("SOP-TRN-001", frozenset({"DSP"}), docs_dir=tmp_path)
    assert doc["version"] == "2.0"
    assert find_document("SOP-TRN-001", frozenset({"FIN"}), docs_dir=tmp_path) is None
    assert find_document("POL-TRN-001", frozenset({"DSP"}), docs_dir=tmp_path) is None


def test_keyword_rules_handle_text_without_diacritics():
    assert incident.keyword_types("xe bi tai nan tren duong") == ["SAFETY"]
    assert "LOSS" in incident.keyword_types("phat hien mat hang 2 kien")
    assert incident.keyword_types("Nổ lốp xe ở km 20") == ["BREAKDOWN"]


# ---------- Ghép tool của Section 2 và Section 3 ----------


def test_sop_excerpts_come_from_section2_tool(ai, login, trips):
    out = _output(_analyze(ai, login, trips["first"], "Xe bị kẹt xe ở Thủ Đức, dự kiến trễ."))
    assert out["sop"]["mode"] == "OKA_TOOL" and out["sop"]["items"]
    assert all(c["doc_code"].startswith(("SOP", "POL", "TPL")) for c in out["sop"]["items"])


def test_attached_evidence_is_summarized_by_section3_tool(ai, login, trips):
    att = trips["data"].evidence()
    r = ai.post("/ai/waa/incidents/analyze", headers=login("dsp1"), json={
        "trip_code": trips["first"], "description": "Hàng bị móp 2 thùng, có ảnh chụp kèm theo.",
        "attachment_code": att})
    out = _output(r)
    ev = out["evidence_summary"]
    assert ev["status"] == "OK" and ev["result_code"].startswith("AIR-")
    trace = ai.get(f"/ai/traces/{out['trace_code']}", headers=login("dsp1")).json()
    assert [s["tool"] for s in trace["steps"]][:3] == ["get_trip", "get_vehicle_schedule", "summarize_evidence"]


def test_unreadable_evidence_does_not_stop_the_agent(ai, login, trips):
    r = ai.post("/ai/waa/incidents/analyze", headers=login("dsp1"), json={
        "trip_code": trips["first"], "description": "Hàng bị móp 2 thùng, có ảnh chụp kèm theo.",
        "attachment_code": "ATT-999999"})
    out = _output(r)
    assert out["evidence_summary"]["status"] == "UNAVAILABLE"
    assert out["assessment"]["incident_type"] == "DAMAGE"


def test_two_analyses_at_the_same_moment_do_not_share_a_trace(ai, login, trips):
    a = _output(_analyze(ai, login, trips["first"], "Xe bị kẹt xe ở Thủ Đức."))
    b = _output(_analyze(ai, login, trips["first"], "Xe chết máy ở Long Thành."))
    assert a["trace_code"] != b["trace_code"]
    assert b["assessment"]["incident_type"] == "BREAKDOWN"
