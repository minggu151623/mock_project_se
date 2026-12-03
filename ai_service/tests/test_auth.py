"""Xác thực qua phiên của core."""

from ai_service.tests.conftest import PASSWORD


def test_missing_token_is_401(ai):
    r = ai.get("/ai/me")
    assert r.status_code == 401
    assert r.json()["error"]["code"] == "UNAUTHORIZED"


def test_invalid_token_is_rejected_by_core(ai):
    assert ai.get("/ai/me", headers={"Authorization": "Bearer khong-hop-le"}).status_code == 401


def test_me_lists_only_features_for_user_roles(ai, login):
    sal = ai.get("/ai/me", headers=login("sal1")).json()
    assert sal["username"] == "sal1" and sal["roles"] == ["SAL"]
    # Danh sách lấy từ registry, để mỗi phần thêm tính năng không phải sửa test này.
    from ai_service.features import FEATURES

    def expected(roles):
        return [f.name for f in FEATURES.values() if f.roles & roles]

    assert [f["name"] for f in sal["features"]] == expected({"SAL"})
    assert "demo_request_summary" in expected({"SAL"})
    dsp = [f["name"] for f in ai.get("/ai/me", headers=login("dsp1")).json()["features"]]
    assert dsp == expected({"DSP"}) and "demo_request_summary" not in dsp
    adm = [f["name"] for f in ai.get("/ai/me", headers=login("adm1")).json()["features"]]
    assert adm == expected({"ADM"})

    sal_names = {f["name"] for f in sal["features"]}
    assert "demo_request_summary" in sal_names
    assert {"ai2_knowledge_qa", "ai2_template_finder", "ai2_record_assistant", "ai2_doc_compare"} <= sal_names
    assert "maa01_query" in sal_names and "maa02_morning_bulletin" not in sal_names

    dsp_names = {f["name"] for f in ai.get("/ai/me", headers=login("dsp1")).json()["features"]}
    assert "demo_request_summary" not in dsp_names
    assert {"ai2_knowledge_qa", "ai2_template_finder", "ai2_record_assistant", "ai2_doc_compare"} <= dsp_names
    assert "maa01_query" in dsp_names and "maa02_morning_bulletin" not in dsp_names

    adm_names = {f["name"] for f in ai.get("/ai/me", headers=login("adm1")).json()["features"]}
    assert "demo_request_summary" not in adm_names
    assert "ai2_record_assistant" not in adm_names
    assert {"ai2_knowledge_qa", "ai2_template_finder", "ai2_doc_compare"} <= adm_names
    assert "maa01_query" not in adm_names and "maa02_morning_bulletin" not in adm_names
    mgr_names = {f["name"] for f in ai.get("/ai/me", headers=login("mgr1")).json()["features"]}
    assert {"maa01_query", "maa02_morning_bulletin"} <= mgr_names


def test_session_cookie_from_core_login_works(ai, core_http):
    """Cổng AI đăng nhập qua proxy /api của core, cookie session_token dùng được cho /ai."""
    r = core_http.post("/api/auth/login", json={"username": "sal1", "password": PASSWORD})
    token = r.cookies.get("session_token")
    assert token
    ai.cookies.set("session_token", token)
    assert ai.get("/ai/me").status_code == 200


def test_logout_on_core_revokes_ai_access(ai, core_http, login):
    headers = login("sal1")
    assert ai.get("/ai/me", headers=headers).status_code == 200
    core_http.post("/api/auth/logout", headers=headers).raise_for_status()
    assert ai.get("/ai/me", headers=headers).status_code == 401


def test_locked_user_loses_ai_access(ai, core_http, login):
    headers = login("sal1")
    r = core_http.post("/api/admin/users/sal1/status", headers=login("adm1"),
                       json={"status": "LOCKED", "reason": "Khóa để kiểm thử", "version": 1})
    assert r.status_code == 200, r.text
    assert ai.get("/ai/me", headers=headers).status_code in (401, 403)  # core quyết định mã lỗi
