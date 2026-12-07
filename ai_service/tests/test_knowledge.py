"""Kiểm thử đầy đủ Section 2 (AI2 – Trợ lý tri thức nghiệp vụ): Ingestion, Index/Eval/Rollback, OKA-01..04, Tool Section 5."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest

from ai_service.agent import AgentRunner, ScriptedPolicy, Step, Stop
from ai_service.auth import AIUser
from ai_service.errors import Conflict
from ai_service.knowledge import indexer, parser, qa
from ai_service.knowledge.tools import TRA_CUU_QUY_DINH_TOOL
from ai_service.llm import ProviderFailed
from ai_service.tests.conftest import PASSWORD


@pytest.fixture
def extra_users(core_http, login):
    """Tạo thêm tài khoản WHS và FIN qua API quản trị thật của core."""
    adm = login("adm1")
    for username, role in (("whs1", "WHS"), ("fin1", "FIN")):
        r = core_http.post(
            "/api/admin/users",
            headers=adm,
            json={
                "username": username,
                "full_name": username,
                "password": PASSWORD,
                "roles": [role],
                "must_change_password": False,
            },
        )
        assert r.status_code == 201, r.text
    return ("whs1", "fin1")


def _confirm_order(core_http, login, service_type: str, service_data: dict, phone_suffix: str = "1") -> dict:
    sal = login("sal1")
    cust = core_http.post(
        "/api/sales/customers",
        headers=sal,
        json={
            "customer_type": "BUSINESS",
            "name": f"KH Test {service_type}",
            "contact_name": "Nguyen A",
            "phone": f"090911122{phone_suffix}",
        },
    )
    assert cust.status_code == 201, cust.text
    cust_code = cust.json()["code"]

    req = core_http.post(
        "/api/sales/requests",
        headers=sal,
        json={
            "service_type": service_type,
            "contact": {"name": f"KH Test {service_type}", "contact_name": "Nguyen A", "phone": f"090911122{phone_suffix}"},
            "service_data": service_data,
        },
    )
    assert req.status_code == 201, req.text
    req_data = req.json()
    req_code = req_data["code"]
    patched = core_http.patch(
        f"/api/sales/requests/{req_code}",
        headers=sal,
        json={"version": req_data["version"], "customer_code": cust_code, "status": "CLARIFYING"},
    )
    assert patched.status_code == 200, patched.text

    quote = core_http.post(
        "/api/sales/quotes",
        headers=sal,
        json={
            "request_code": req_code,
            "valid_until": str(date(2026, 12, 20)),
            "service_data": service_data,
            "terms": "Thanh toán trong 7 ngày",
            "lines": [{"description": "Cước dịch vụ", "quantity": 1, "unit_price_vnd": 2_500_000}],
        },
    )
    assert quote.status_code == 201, quote.text
    qcode = quote.json()["code"]
    assert core_http.post(f"/api/sales/quotes/{qcode}/issue", headers=sal).status_code == 200
    resp = core_http.post(
        f"/api/sales/quotes/{qcode}/response",
        headers=sal,
        json={
            "accepted": True,
            "channel": "EMAIL",
            "content": "Khách đồng ý báo giá",
            "payment_due_date": str(date(2026, 12, 30)),
        },
    )
    assert resp.status_code == 200, resp.text
    return resp.json()


# ---------- 1. Ingestion, chunking, bảo toàn bảng & tách phiên bản ----------


def test_ingestion_covers_33_srs_codes_preserves_tables_and_isolates_versions():
    docs = parser.load_business_documents(indexer.default_docs_dir())
    codes = {d.meta.code for d in docs}
    assert len(codes) == 33
    assert {"ORG-COM-001", "SOP-ADM-001", "SOP-TRN-001", "TPL-TRN-001", "TPL-WHS-001", "POL-PAY-001"} <= codes

    # Kiểm tra bảo toàn bảng Markdown (không cắt ngang dòng bảng)
    table_chunks = [ch for d in docs for ch in d.chunks if ch.has_table]
    assert len(table_chunks) >= 5
    for ch in table_chunks:
        pipe_lines = [ln for ln in ch.text.splitlines() if "|" in ln]
        assert len(pipe_lines) >= 3

    # Kiểm tra tách biệt tuyệt đối giữa các phiên bản của cùng một tài liệu
    sop_adm_versions = {d.meta.version: d for d in docs if d.meta.code == "SOP-ADM-001"}
    assert set(sop_adm_versions) == {"1.0", "1.1"}
    assert sop_adm_versions["1.0"].meta.status == "SUPERSEDED"
    assert sop_adm_versions["1.1"].meta.status == "ACTIVE"
    for v, doc in sop_adm_versions.items():
        for ch in doc.chunks:
            assert ch.version == v
            assert f"@v{v}#" in ch.chunk_id
            other = "1.1" if v == "1.0" else "1.0"
            assert f"[SOP-ADM-001 v{other} |" not in ch.text


def test_website_cms_content_is_ingested_via_core_public_api(ai, core_http, login):
    adm = login("adm1")
    created = core_http.post(
        "/api/admin/cms/contents",
        headers=adm,
        json={
            "slug": "chinh-sach-bao-hiem-hang-hoa-dac-biet",
            "content_type": "SERVICE",
            "service_type": "TRANSPORT",
            "title": "Hướng dẫn đóng gói hàng dễ vỡ trên website",
            "summary": "Hàng dễ vỡ cần bọc xốp chống sốc 3 lớp và dán nhãn Fragile trước khi bàn giao.",
            "body_html": "<h2>1. Quy chuẩn đóng gói</h2><p>Dùng thùng carton 5 lớp và chèn xốp chống va đập.</p>",
            "status": "PUBLISHED",
        },
    )
    assert created.status_code == 201, created.text

    build = ai.post("/ai/knowledge/index/build", headers=adm, json={"version": "v2-web", "include_website": True})
    assert build.status_code == 201, build.text
    assert build.json()["payload"]["website_document_count"] >= 1

    act = ai.post("/ai/knowledge/index/activate", headers=adm, json={"version": "v2-web", "reason": "Cập nhật CMS"})
    assert act.status_code == 200, act.text
    assert act.json()["metrics"]["recall_at_5"] >= 0.90

    ans = ai.post(
        "/ai/knowledge/qa",
        headers=login("dsp1"),
        json={"question": "Hướng dẫn đóng gói hàng dễ vỡ và nhãn Fragile trên website quy định thế nào?"},
    )
    assert ans.status_code == 200, ans.text
    body = ans.json()
    assert body["index_version"] == "v2-web"
    assert body["result"]["output"]["grounded"] is True
    assert any(c["source_kind"] == "WEBSITE_CMS" for c in body["citations"])


# ---------- 2. Eval gate trước khi kích hoạt index và Rollback ----------


def test_index_eval_gate_blocks_bad_index_and_supports_rollback(ai, ai_app, ai_conn, clock, login, tmp_path):
    adm = login("adm1")
    # Chỉ ADM được build/activate index
    assert ai.post("/ai/knowledge/index/build", headers=login("sal1"), json={"version": "v2"}).status_code == 403
    assert ai.post("/ai/knowledge/index/activate", headers=login("mgr1"),
                   json={"version": "v1", "reason": "Thử kích hoạt"}).status_code == 403

    # Trigger bootstrap v1
    assert ai.get("/ai/knowledge/index", headers=adm).json()["active_version"] == "v1"

    # Tạo 1 thư mục tài liệu rỗng/thiếu để kiểm cổng eval từ chối kích hoạt
    bad_dir = tmp_path / "empty_docs"
    bad_dir.mkdir()
    indexer.stage_index(ai_conn, ai_app.state.settings, version="v-bad", actor="adm1", now=clock(),
                        include_website=False, docs_dir=bad_dir)
    from ai_eval.knowledge.eval_knowledge import evaluate_index_data

    with pytest.raises(Conflict) as exc_info:
        indexer.activate_index_with_eval(
            ai_conn, ai_app.state.settings, version="v-bad", reason="Thử bản thiếu tài liệu",
            actor="adm1", now=clock(), evaluator=evaluate_index_data,
        )
    assert exc_info.value.code == "EVAL_GATE_FAILED"
    # Bản đang chạy vẫn là v1
    assert ai.get("/ai/knowledge/index", headers=adm).json()["active_version"] == "v1"

    # Build bản hợp lệ v2, kích hoạt qua eval gate rồi rollback về v1
    assert ai.post("/ai/knowledge/index/build", headers=adm, json={"version": "v2"}).status_code == 201
    act = ai.post("/ai/knowledge/index/activate", headers=adm, json={"version": "v2", "reason": "Đạt eval"})
    assert act.status_code == 200 and act.json()["version"]["active"] is True
    assert ai.get("/ai/knowledge/index", headers=adm).json()["active_version"] == "v2"

    rb = ai.post("/ai/admin/features/ai2_knowledge_qa/versions/INDEX/v1/activate", headers=adm,
                 json={"reason": "Rollback kiểm thử"})
    assert rb.status_code == 200
    assert ai.get("/ai/knowledge/index", headers=adm).json()["active_version"] == "v1"


# ---------- 3. OKA-01: Hỏi đáp theo vai trò, trích dẫn hợp lệ & "chưa đủ căn cứ" ----------


def test_oka01_role_scoped_qa_citations_and_feedback(ai, login):
    # ADM hỏi quy trình sự cố & kill switch (SOP-ADM-001 v1.1 ACTIVE)
    r_adm = ai.post(
        "/ai/knowledge/qa",
        headers=login("adm1"),
        json={"question": "Khi phát hiện tính năng AI bị lỗi thì ADM kích hoạt Kill Switch và rollback thế nào?"},
    )
    assert r_adm.status_code == 200, r_adm.text
    body = r_adm.json()
    assert body["result"]["output"]["grounded"] is True
    assert body["citations"]
    assert all(c["status"] == "ACTIVE" for c in body["citations"])
    assert any(c["doc_code"] == "SOP-ADM-001" and c["version"] == "1.1" for c in body["citations"])

    # Ghi nhận feedback ACCEPT trên kết quả có phiên bản
    fb = ai.post(
        f"/ai/results/{body['result']['code']}/feedback",
        headers=login("adm1"),
        json={"decision": "ACCEPT", "result_version": 1, "comment": "Trích dẫn đúng mục 3.1"},
    )
    assert fb.status_code == 200 and fb.json()["status"] == "ACCEPTED"

    # SAL hỏi cùng nội dung thuộc SOP-ADM-001 -> KHÔNG lộ tài liệu trái quyền, trả "chưa đủ căn cứ"
    r_sal = ai.post(
        "/ai/knowledge/qa",
        headers=login("sal1"),
        json={"question": "Quy trình ADM kích hoạt Kill Switch ngắt khẩn cấp AI trong SOP-ADM-001 là gì?"},
    )
    assert r_sal.status_code == 200
    sal_out = r_sal.json()["result"]["output"]
    assert sal_out["status"] == "INSUFFICIENT_EVIDENCE"
    assert sal_out["grounded"] is False
    assert r_sal.json()["citations"] == []
    assert "chưa đủ căn cứ" in sal_out["answer"].casefold()


def test_oka01_abstains_on_live_data_and_strips_hallucinated_citations(ai, provider, login):
    # Câu hỏi số liệu hiện thời -> trả chưa đủ căn cứ
    r_live = ai.post(
        "/ai/knowledge/qa",
        headers=login("sal1"),
        json={"question": "Đơn hàng ORD-000001 hiện tại còn nợ bao nhiêu tiền?"},
    )
    assert r_live.status_code == 200
    assert r_live.json()["result"]["output"]["status"] == "INSUFFICIENT_EVIDENCE"
    assert r_live.json()["result"]["output"]["live_data_redirect"] is True

    # Giả lập model cố tình bịa mã trích dẫn hoặc trích tài liệu cấm -> hậu kiểm phải loại bỏ và hạ về chưa đủ căn cứ
    orig = provider.handlers[qa.FEATURE]
    provider.on(
        qa.FEATURE,
        lambda call: {
            "grounded": True,
            "answer": "Bịa đặt dựa trên POL-ADM-001 và POL-FAKE-999.",
            "key_points": ["Điểm bịa"],
            "citations": [
                {"doc_code": "POL-ADM-001", "version": "1.0", "section_id": "1.1"},
                {"doc_code": "POL-FAKE-999", "version": "9.9", "section_id": "9"},
            ],
        },
    )
    try:
        r_fake = ai.post(
            "/ai/knowledge/qa",
            headers=login("sal1"),
            json={"question": "Báo giá ở trạng thái nào mới được xuất PDF gửi khách hàng?"},
        )
        assert r_fake.status_code == 200
        out = r_fake.json()["result"]["output"]
        assert out["grounded"] is False
        assert out["status"] == "INSUFFICIENT_EVIDENCE"
        assert r_fake.json()["citations"] == []
    finally:
        provider.on(qa.FEATURE, orig)


# ---------- 4. OKA-02: Tìm biểu mẫu chỉ đề xuất ACTIVE ----------


def test_oka02_recommends_only_active_templates_never_superseded_or_draft(ai, login, extra_users):
    # DSP tìm biểu mẫu sự cố vận tải -> phải chọn TPL-TRN-001 v1.1 (ACTIVE), KHÔNG chọn v1.0 (SUPERSEDED)
    r_dsp = ai.post(
        "/ai/knowledge/templates",
        headers=login("dsp1"),
        json={"situation": "Xe chở hàng bị hư hại hàng hóa trên đường cần lập biên bản sự cố báo MGR"},
    )
    assert r_dsp.status_code == 200, r_dsp.text
    recs = r_dsp.json()["recommendations"]
    assert recs
    assert all(r["status"] == "ACTIVE" for r in recs)
    assert any(r["doc_code"] == "TPL-TRN-001" and r["version"] == "1.1" for r in recs)
    assert not any(r["doc_code"] == "TPL-TRN-001" and r["version"] == "1.0" for r in recs)

    # WHS tìm phiếu kho -> phải chọn TPL-WHS-001 v1.0 (ACTIVE), KHÔNG chọn v1.1 (DRAFT)
    r_whs = ai.post(
        "/ai/knowledge/templates",
        headers=login("whs1"),
        json={"situation": "Thủ kho lập phiếu nhập kho và xuất kho cho lô hàng"},
    )
    assert r_whs.status_code == 200, r_whs.text
    w_recs = r_whs.json()["recommendations"]
    assert w_recs
    assert all(r["status"] == "ACTIVE" for r in w_recs)
    assert any(r["doc_code"] == "TPL-WHS-001" and r["version"] == "1.0" for r in w_recs)
    assert not any(r["version"] == "1.1" and r["doc_code"] == "TPL-WHS-001" for r in w_recs)


# ---------- 5. OKA-04: Trợ lý ngữ cảnh hồ sơ, checklist & kiểm version ----------


def test_oka04_request_checklist_and_stale_version_detection(ai, core_http, login, make_request):
    req = make_request()
    sal = login("sal1")
    r1 = ai.post(
        "/ai/knowledge/context",
        headers=sal,
        json={"record_code": req["code"], "expected_version": req["version"]},
    )
    assert r1.status_code == 200, r1.text
    body = r1.json()
    assert body["record"]["status"] == "NEW"
    assert body["record"]["version"] == req["version"]
    assert any("CLARIFYING" in s["step"] for s in body["checklist"])
    assert body["citations"]

    # Cập nhật yêu cầu trên core làm tăng version lên +1
    patch = core_http.patch(
        f"/api/sales/requests/{req['code']}",
        headers=sal,
        json={"version": req["version"], "status": "CLARIFYING", "clarification": "Đã gọi khách xác nhận"},
    )
    assert patch.status_code == 200, patch.text

    # Gọi lại OKA-04 với expected_version cũ -> bắt buộc trả 409 STALE_RECORD_VERSION yêu cầu tải lại
    stale = ai.post(
        "/ai/knowledge/context",
        headers=sal,
        json={"record_code": req["code"], "expected_version": req["version"]},
    )
    assert stale.status_code == 409
    err = stale.json()["error"]
    assert err["code"] == "STALE_RECORD_VERSION"
    assert err["details"]["action"] == "RELOAD_REQUIRED"
    assert err["details"]["current_version"] == patch.json()["version"]


def test_oka04_trip_rental_lot_and_order_workflows(ai, core_http, login, extra_users, clock):
    sal = login("sal1")
    dsp = login("dsp1")
    whs = login("whs1")
    fin = login("fin1")

    # 1) Đơn TRANSPORT + chuyến TRP + sự cố DAMAGE -> cảnh báo báo cáo MGR & TPL-TRN-001
    trn = _confirm_order(
        core_http, login, "TRANSPORT",
        {
            "pickup_address": "Cát Lái", "delivery_address": "Bình Dương",
            "cargo_description": "Hàng điện tử", "cargo_weight_kg": 1000,
            "planned_pickup_at": "2026-12-02T08:00:00+07:00",
        },
        phone_suffix="1",
    )
    order_code = trn["order"]["code"]
    trip_code = trn["order"]["operational_code"]

    # Kiểm tra ORD trên OKA-04 (FIN được xem đơn)
    r_ord = ai.post("/ai/knowledge/context", headers=fin, json={"record_code": order_code})
    assert r_ord.status_code == 200, r_ord.text
    assert any("thanh toán" in s["step"].casefold() for s in r_ord.json()["checklist"])

    # Tạo sự cố DAMAGE trên chuyến TRP và kiểm tra OKA-04
    inc = core_http.post(
        f"/api/trips/{trip_code}/incidents",
        headers=dsp,
        json={
            "incident_type": "DAMAGE",
            "occurred_at": "2026-12-01T00:00:00Z",
            "description": "Rách 2 thùng hàng khi bốc xếp",
            "handler_name": "Tài xế Bình",
        },
    )
    assert inc.status_code == 201, inc.text
    r_trp = ai.post("/ai/knowledge/context", headers=dsp, json={"record_code": trip_code})
    assert r_trp.status_code == 200, r_trp.text
    assert any("MGR" in w for w in r_trp.json()["blocking_warnings"])
    assert any(s["blocking"] for s in r_trp.json()["checklist"])

    # 2) Đơn RENTAL -> hồ sơ RNT
    rnt = _confirm_order(
        core_http, login, "RENTAL",
        {
            "vehicle_type": "TRUCK_5T",
            "min_capacity_kg": 3000,
            "requested_start": "2026-12-03T08:00:00+07:00",
            "requested_end": "2026-12-04T17:00:00+07:00",
            "purpose": "Chở hàng nội thành",
        },
        phone_suffix="2",
    )
    r_rnt = ai.post("/ai/knowledge/context", headers=dsp, json={"record_code": rnt["order"]["operational_code"]})
    assert r_rnt.status_code == 200, r_rnt.text
    assert any("RESERVED" in s["step"] for s in r_rnt.json()["checklist"])

    # 3) Đơn WAREHOUSE -> lô LOT
    wh = _confirm_order(
        core_http, login, "WAREHOUSE",
        {
            "cargo_description": "50 kiện linh kiện",
            "expected_in_at": "2026-12-03T08:00:00+07:00",
            "expected_out_at": "2026-12-18T17:00:00+07:00",
            "lines": [{"item_code": "LK-01", "item_name": "Linh kiện điện tử", "unit_code": "CASE", "expected_qty": 50}],
        },
        phone_suffix="3",
    )
    lot_code = wh["order"]["operational_code"]
    r_lot = ai.post("/ai/knowledge/context", headers=whs, json={"record_code": lot_code})
    assert r_lot.status_code == 200, r_lot.text
    assert r_lot.json()["record"]["status"] == "WAITING_RECEIPT"
    assert any("PN-" in s["step"] for s in r_lot.json()["checklist"])


def test_oka04_checklist_only_shows_permitted_steps_and_follows_br15(ai, core_http, login, extra_users):
    """SRS OKA-04: chỉ hiện bước người dùng có quyền; bước hủy đơn khớp WAA-04 (BR-15)."""
    from ai_service.waa.change import cancel_eligibility

    trn = _confirm_order(
        core_http, login, "TRANSPORT",
        {
            "pickup_address": "Cát Lái", "delivery_address": "Thủ Đức",
            "cargo_description": "Thiết bị", "cargo_weight_kg": 800,
            "planned_pickup_at": "2026-12-05T08:00:00+07:00",
        },
        phone_suffix="7",
    )
    order_code = trn["order"]["code"]

    # SAL không hủy được đơn: bước hủy nằm ở nhóm "cần người khác", không nằm trong checklist.
    sal = ai.post("/ai/knowledge/context", headers=login("sal1"), json={"record_code": order_code}).json()
    assert sal["checklist"] and all(s["can_current_user_execute"] for s in sal["checklist"])
    assert not any("Hủy đơn" in s["step"] for s in sal["checklist"])
    assert any("Hủy đơn" in s["step"] and s["allowed_roles"] == ["MGR"] for s in sal["other_role_steps"])

    # MGR: đơn chưa thu tiền, chưa vận hành -> hủy được, giống kết luận của WAA-04.
    mgr = ai.post("/ai/knowledge/context", headers=login("mgr1"), json={"record_code": order_code}).json()
    detail = core_http.get(f"/api/sales/orders/{order_code}", headers=login("mgr1")).json()
    assert cancel_eligibility(detail)["can_cancel"] is True
    assert any("Hủy đơn" in s["step"] for s in mgr["checklist"])

    # Có khoản thu hiệu lực -> BR-15 chặn hủy: không còn bước hủy ở bất kỳ nhóm nào, nêu lý do và rule.
    pay = core_http.post(
        f"/api/sales/orders/{order_code}/payments", headers={**login("fin1"), "Idempotency-Key": "oka04-br15"},
        json={"amount_vnd": 100_000, "occurred_at": "2026-12-01T09:00:00+07:00", "method": "CASH"},
    )
    assert pay.status_code == 201, pay.text
    detail = core_http.get(f"/api/sales/orders/{order_code}", headers=login("mgr1")).json()
    assert cancel_eligibility(detail)["can_cancel"] is False
    for user in ("mgr1", "sal1"):
        body = ai.post("/ai/knowledge/context", headers=login(user), json={"record_code": order_code}).json()
        steps = body["checklist"] + body["other_role_steps"]
        assert not any("Hủy đơn" in s["step"] for s in steps), user
        assert any(w.startswith("Không hủy được") and "BR-15" in w for w in body["blocking_warnings"]), user


# ---------- 6. OKA-03: So sánh phiên bản tài liệu & phân quyền ----------


def test_oka03_compare_versions_and_enforce_doc_rbac(ai, login):
    # ADM so sánh SOP-ADM-001 v1.0 vs v1.1 -> thành công, phát hiện mục mới 3/3.1/3.2
    r_adm = ai.post(
        "/ai/knowledge/compare",
        headers=login("adm1"),
        json={"doc_code": "SOP-ADM-001", "from_version": "1.0", "to_version": "1.1"},
    )
    assert r_adm.status_code == 200, r_adm.text
    out = r_adm.json()["result"]["output"]
    added_ids = {s["section_id"] for s in out["added_sections"]}
    assert "3.1" in added_ids and "3.2" in added_ids
    assert r_adm.json()["before_text"] != r_adm.json()["after_text"]

    # DSP được so sánh SOP-TRN-001 v1.0 vs v1.1
    r_dsp_ok = ai.post(
        "/ai/knowledge/compare",
        headers=login("dsp1"),
        json={"doc_code": "SOP-TRN-001", "from_version": "1.0", "to_version": "1.1"},
    )
    assert r_dsp_ok.status_code == 200, r_dsp_ok.text

    # DSP KHÔNG được so sánh SOP-ADM-001 -> 403
    r_dsp_deny = ai.post(
        "/ai/knowledge/compare",
        headers=login("dsp1"),
        json={"doc_code": "SOP-ADM-001", "from_version": "1.0", "to_version": "1.1"},
    )
    assert r_dsp_deny.status_code == 403

    # GET /ai/knowledge/documents không liệt kê SOP-ADM-001 cho DSP
    dsp_docs = {d["code"] for d in ai.get("/ai/knowledge/documents", headers=login("dsp1")).json()["items"]}
    assert "SOP-TRN-001" in dsp_docs
    assert "SOP-ADM-001" not in dsp_docs


# ---------- 7. Agent Tool `tra_cuu_quy_dinh` cho Section 5 ----------


def test_tra_cuu_quy_dinh_tool_in_agent_runner(ai_app, ai_conn, clock, login):
    dsp_token = login("dsp1")["Authorization"].split()[1]
    dsp_user = AIUser("dsp1", frozenset({"DSP"}), token=dsp_token)
    assert TRA_CUU_QUY_DINH_TOOL.effect == "READ"

    runner = AgentRunner("ai2_knowledge_qa", [TRA_CUU_QUY_DINH_TOOL], max_steps=3)
    policy = ScriptedPolicy([
        lambda s: Step("tra_cuu_quy_dinh", {
            "query": "Sự cố hư hại hàng hóa DAMAGE trên chuyến vận tải xử lý phân cấp thế nào?",
            "doc_types": ["SOP", "TPL"],
            "top_k": 5,
        }),
        lambda s: Stop("DONE", "Đã tra cứu quy định xử lý sự cố", s.last("tra_cuu_quy_dinh")),
    ])
    trace = runner.run(
        ai_conn, core=ai_app.state.core, user=dsp_user, subject_ref="TRP-000001",
        policy=policy, now=clock(), settings=ai_app.state.settings,
    )
    assert trace["status"] == "DONE"
    assert trace["steps"][0]["outcome"] == "OK"
    assert trace["steps"][0]["sources"]
    assert any(src.startswith("SOP-TRN-001@v1.1#") for src in trace["steps"][0]["sources"])
    # Đảm bảo không trả bản SUPERSEDED v1.0 hay tài liệu ADM
    assert not any("@v1.0#" in src and src.startswith("SOP-TRN-001") for src in trace["steps"][0]["sources"])
    assert not any(src.startswith("SOP-ADM-001") for src in trace["steps"][0]["sources"])


# ---------- 8. NFR: Kill switch & Provider fallback ----------


def test_kill_switch_and_provider_error_return_manual_fallback(ai, core_http, provider, login):
    adm = login("adm1")
    sal = login("sal1")
    # Tắt tính năng OKA-01 -> trả 503 + fallback MANUAL, trong khi core vẫn chạy bình thường
    assert ai.put("/ai/admin/features/ai2_knowledge_qa", headers=adm,
                  json={"enabled": False, "reason": "Kiểm thử kill switch"}).status_code == 200
    r = ai.post("/ai/knowledge/qa", headers=sal, json={"question": "Ba dịch vụ của công ty là gì?"})
    assert r.status_code == 503
    assert r.json()["error"]["code"] == "AI_FEATURE_DISABLED"
    assert r.json()["error"]["details"]["fallback"] == "MANUAL"
    assert core_http.get("/api/public/contents").status_code == 200

    # Bật lại và kiểm lỗi provider -> trả 503 AI_UNAVAILABLE + fallback MANUAL
    assert ai.put("/ai/admin/features/ai2_knowledge_qa", headers=adm,
                  json={"enabled": True, "reason": "Bật lại sau kiểm thử"}).status_code == 200
    orig = provider.handlers[qa.FEATURE]
    provider.on(qa.FEATURE, lambda call: (_ for _ in ()).throw(ProviderFailed("UPSTREAM_DOWN")))
    try:
        r2 = ai.post("/ai/knowledge/qa", headers=sal, json={"question": "Ba dịch vụ của công ty là gì?"})
        assert r2.status_code == 503
        assert r2.json()["error"]["code"] == "AI_UNAVAILABLE"
        assert r2.json()["error"]["details"]["fallback"] == "MANUAL"
    finally:
        provider.on(qa.FEATURE, orig)
