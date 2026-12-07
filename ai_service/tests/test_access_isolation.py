"""Cô lập dữ liệu AI giữa người dùng và giữa các tab dùng chung cookie phiên."""

import pytest

from ai_service import jobs
from ai_service.documents import files
from ai_service.errors import NotFound


def _summary(ai, login, code, user="sal1", headers=None):
    return ai.post("/ai/demo/request-summary", headers={**login(user), **(headers or {})},
                   json={"request_code": code})


def test_adm_cannot_read_other_users_result_but_mgr_can(ai, login, make_request):
    result = _summary(ai, login, make_request()["code"]).json()["result"]
    # Core không cho ADM đọc yêu cầu/đơn; AI không được mở rộng hơn core.
    assert ai.get(f"/ai/results/{result['code']}", headers=login("adm1")).status_code == 404
    assert ai.get(f"/ai/results/{result['code']}", headers=login("mgr1")).status_code == 200


def test_adm_cannot_read_other_users_job(ai, login, ai_conn, clock):
    job, _ = jobs.enqueue(ai_conn, kind="demo", job_key="iso-1", payload={}, created_by="sal1", now=clock())
    assert ai.get(f"/ai/jobs/{job['code']}", headers=login("adm1")).status_code == 404
    assert ai.get(f"/ai/jobs/{job['code']}", headers=login("sal2")).status_code == 404
    assert ai.get(f"/ai/jobs/{job['code']}", headers=login("mgr1")).status_code == 200
    assert ai.get(f"/ai/jobs/{job['code']}", headers=login("sal1")).status_code == 200


def test_adm_cannot_load_other_users_document(ai_app, ai_conn, clock):
    pdf = b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n"
    doc = files.save(ai_conn, ai_app.state.settings.files_dir, filename="bien-ban.pdf", data=pdf,
                     username="dsp1", now=clock())
    with pytest.raises(NotFound):
        files.get(ai_conn, doc["code"], username="adm1", roles=frozenset({"ADM"}))
    assert files.get(ai_conn, doc["code"], username="mgr1", roles=frozenset({"MGR"}))["code"] == doc["code"]


def test_feedback_from_non_owner_looks_like_missing_code(ai, login, make_request, ai_conn):
    result = _summary(ai, login, make_request()["code"]).json()["result"]
    body = {"decision": "ACCEPT", "result_version": 1}
    other = ai.post(f"/ai/results/{result['code']}/feedback", headers=login("sal2"), json=body)
    missing = ai.post("/ai/results/AIR-999999/feedback", headers=login("sal2"), json=body)
    assert other.status_code == missing.status_code == 404
    assert other.json()["error"]["code"] == missing.json()["error"]["code"] == "NOT_FOUND"
    assert ai_conn.execute("SELECT COUNT(*) FROM ai_feedback WHERE result_code=?",
                           (result["code"],)).fetchone()[0] == 0


def test_request_from_tab_showing_another_user_is_rejected(ai, login, make_request, ai_conn):
    req = make_request()
    before = ai_conn.execute("SELECT COUNT(*) FROM ai_results").fetchone()[0]
    # Tab đang hiện sal2 nhưng cookie đã thuộc về sal1 (tab khác vừa đăng nhập).
    r = _summary(ai, login, req["code"], user="sal1", headers={"X-AI-Expected-User": "sal2"})
    assert r.status_code == 409
    assert r.json()["error"]["code"] == "SESSION_USER_CHANGED"
    assert ai_conn.execute("SELECT COUNT(*) FROM ai_results").fetchone()[0] == before  # không chạy, không ghi

    ok = _summary(ai, login, req["code"], user="sal1", headers={"X-AI-Expected-User": "sal1"})
    assert ok.status_code == 200 and ok.json()["result"]["username"] == "sal1"
    # Không gửi header (client khác, script) thì vẫn chạy như cũ.
    assert ai.get("/ai/me", headers=login("sal2")).json()["username"] == "sal2"
