"""Luồng mẫu đi qua toàn bộ nền tảng, với core thật."""


def _summary(ai, login, code, user="sal1"):
    return ai.post("/ai/demo/request-summary", headers=login(user), json={"request_code": code})


def test_summary_reads_core_with_user_token_and_proposes_write(ai, login, make_request, core_http):
    req = make_request()
    r = _summary(ai, login, req["code"])
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["request"] == {"code": req["code"], "status": "NEW", "version": req["version"]}
    result = body["result"]
    assert result["status"] == "PROPOSED"
    assert result["versions"]["prompt"] == "demo-request-summary-v1"
    assert result["versions"]["provider"] == "fake"
    assert result["output"]["missing_fields"] == []
    action = body["pending_action"]
    assert action["status"] == "PENDING"
    assert action["method"] == "PATCH" and action["path"] == f"/api/sales/requests/{req['code']}"
    assert action["body"]["version"] == req["version"] and action["body"]["status"] == "CLARIFYING"
    # Chưa xác nhận thì core chưa đổi gì.
    after = core_http.get(f"/api/sales/requests/{req['code']}", headers=login("sal1")).json()
    assert after["status"] == "NEW" and after["version"] == req["version"]


def test_personal_data_is_masked_before_model_and_restored_after(ai, login, make_request, provider):
    req = make_request()
    _summary(ai, login, req["code"])
    sent = provider.calls[-1]
    assert "0912345678" not in sent.user_message
    assert "0908 777 666" not in sent.user_message
    assert "an.nguyen@example.test" not in sent.user_message
    assert "[SDT_1]" in sent.user_message and "[EMAIL_1]" in sent.user_message
    # Mã, khối lượng, địa chỉ giữ nguyên.
    assert "1200" in sent.user_message and "Cảng Cát Lái" in sent.user_message


def test_confirm_writes_to_core_once(ai, login, make_request, core_http):
    req = make_request()
    action = _summary(ai, login, req["code"]).json()["pending_action"]
    r = ai.post(f"/ai/pending-actions/{action['code']}/confirm", headers=login("sal1"))
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "EXECUTED"
    after = core_http.get(f"/api/sales/requests/{req['code']}", headers=login("sal1")).json()
    assert after["status"] == "CLARIFYING"
    assert after["version"] == req["version"] + 1
    assert any(e["event_type"] != "STATUS_CHANGED" for e in after["events"])  # có sự kiện ghi phần làm rõ

    again = ai.post(f"/ai/pending-actions/{action['code']}/confirm", headers=login("sal1"))
    assert again.status_code == 200 and again.json()["status"] == "EXECUTED"
    still = core_http.get(f"/api/sales/requests/{req['code']}", headers=login("sal1")).json()
    assert still["version"] == after["version"]  # bấm lại không ghi lần hai


def test_other_user_cannot_confirm_or_see_action(ai, login, make_request):
    req = make_request()
    action = _summary(ai, login, req["code"]).json()["pending_action"]
    # Người không được giao nhận 404 như mã không tồn tại, không biết đề xuất có thật hay không.
    r = ai.post(f"/ai/pending-actions/{action['code']}/confirm", headers=login("sal2"))
    assert r.status_code == 404
    assert ai.post(f"/ai/pending-actions/{action['code']}/reject", headers=login("sal2")).status_code == 404
    assert ai.get(f"/ai/pending-actions/{action['code']}", headers=login("sal2")).status_code == 404
    assert ai.get(f"/ai/pending-actions/{action['code']}", headers=login("sal1")).json()["status"] == "PENDING"


def test_stale_version_is_rejected_by_core(ai, login, make_request, core_http):
    req = make_request()
    action = _summary(ai, login, req["code"]).json()["pending_action"]
    # Người khác sửa hồ sơ sau khi AI đã đọc.
    core_http.patch(f"/api/sales/requests/{req['code']}", headers=login("sal2"),
                    json={"version": req["version"], "status": "CLARIFYING"}).raise_for_status()
    r = ai.post(f"/ai/pending-actions/{action['code']}/confirm", headers=login("sal1"))
    assert r.status_code == 409
    assert r.json()["error"]["code"] == "VERSION_CONFLICT"
    assert r.json()["error"]["details"]["source"] == "core"
    assert ai.get(f"/ai/pending-actions/{action['code']}", headers=login("sal1")).json()["status"] == "FAILED"


def test_pending_action_expires(ai, login, make_request, clock):
    req = make_request()
    action = _summary(ai, login, req["code"]).json()["pending_action"]
    clock.advance(minutes=16)
    assert ai.get("/ai/me", headers=login("sal1")).status_code == 200  # giữ phiên core còn hoạt động
    clock.advance(minutes=15)
    r = ai.post(f"/ai/pending-actions/{action['code']}/confirm", headers=login("sal1"))
    assert r.status_code == 409
    assert r.json()["error"]["details"]["status"] == "EXPIRED"
    assert ai.get(f"/ai/pending-actions/{action['code']}", headers=login("sal1")).json()["status"] == "EXPIRED"


def test_reject_then_confirm_is_blocked(ai, login, make_request):
    req = make_request()
    action = _summary(ai, login, req["code"]).json()["pending_action"]
    assert ai.post(f"/ai/pending-actions/{action['code']}/reject", headers=login("sal1")).json()["status"] == "REJECTED"
    r = ai.post(f"/ai/pending-actions/{action['code']}/confirm", headers=login("sal1"))
    assert r.status_code == 409


def test_role_without_feature_is_forbidden(ai, login, make_request):
    req = make_request()
    r = _summary(ai, login, req["code"], user="dsp1")
    assert r.status_code == 403


def test_core_permission_still_applies(ai, login, make_request, ai_app):
    """MGR được dùng tính năng, nhưng ghi vào core vẫn do core kiểm quyền (PATCH chỉ cho SAL)."""
    req = make_request()
    action = _summary(ai, login, req["code"], user="mgr1").json()["pending_action"]
    r = ai.post(f"/ai/pending-actions/{action['code']}/confirm", headers=login("mgr1"))
    assert r.status_code == 403
    assert r.json()["error"]["details"]["source"] == "core"


def test_feedback_is_tied_to_result_version(ai, login, make_request):
    req = make_request()
    result = _summary(ai, login, req["code"]).json()["result"]
    ok = ai.post(f"/ai/results/{result['code']}/feedback", headers=login("sal1"),
                 json={"decision": "EDIT", "result_version": 1, "corrected": {"summary": "Sửa lại"}})
    assert ok.status_code == 200, ok.text
    assert ok.json()["status"] == "EDITED" and ok.json()["result_version"] == 2
    stale = ai.post(f"/ai/results/{result['code']}/feedback", headers=login("sal1"),
                    json={"decision": "ACCEPT", "result_version": 1})
    assert stale.status_code == 409 and stale.json()["error"]["code"] == "VERSION_CONFLICT"
    missing = ai.post(f"/ai/results/{result['code']}/feedback", headers=login("sal1"),
                      json={"decision": "EDIT", "result_version": 2})
    assert missing.status_code == 422


def test_other_user_cannot_read_result(ai, login, make_request):
    req = make_request()
    result = _summary(ai, login, req["code"]).json()["result"]
    assert ai.get(f"/ai/results/{result['code']}", headers=login("sal2")).status_code == 404
    assert ai.get(f"/ai/results/{result['code']}", headers=login("mgr1")).status_code == 200


def test_unknown_request_returns_core_error(ai, login):
    r = _summary(ai, login, "REQ-999999")
    assert r.status_code == 404
    assert r.json()["error"]["details"]["source"] == "core"
