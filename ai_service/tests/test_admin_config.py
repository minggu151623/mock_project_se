"""Kill switch, phiên bản prompt/model/index và báo cáo mức dùng."""


def test_kill_switch_stops_feature_and_returns_fallback(ai, login, make_request, ai_conn):
    req = make_request()
    r = ai.put("/ai/admin/features/demo_request_summary", headers=login("adm1"),
               json={"enabled": False, "reason": "Model trả kết quả sai"})
    assert r.status_code == 200
    blocked = ai.post("/ai/demo/request-summary", headers=login("sal1"), json={"request_code": req["code"]})
    assert blocked.status_code == 503
    assert blocked.json()["error"]["code"] == "AI_FEATURE_DISABLED"
    assert blocked.json()["error"]["details"]["fallback"] == "MANUAL"
    audit = ai_conn.execute("SELECT * FROM ai_audit WHERE action='FEATURE_TOGGLE'").fetchone()
    assert audit["actor"] == "adm1" and audit["reason"] == "Model trả kết quả sai"

    ai.put("/ai/admin/features/demo_request_summary", headers=login("adm1"),
           json={"enabled": True, "reason": "Đã sửa prompt"})
    ok = ai.post("/ai/demo/request-summary", headers=login("sal1"), json={"request_code": req["code"]})
    assert ok.status_code == 200


def test_only_adm_changes_ai_config(ai, login):
    for user in ("sal1", "mgr1"):
        r = ai.put("/ai/admin/features/demo_request_summary", headers=login(user),
                   json={"enabled": False, "reason": "Thử tắt"})
        assert r.status_code == 403


def test_versions_register_activate_and_rollback(ai, login, make_request):
    h = login("adm1")
    base = "/ai/admin/features/demo_request_summary/versions"
    assert ai.post(base, headers=h, json={"kind": "PROMPT", "version": "v1", "activate": True}).status_code == 201
    assert ai.post(base, headers=h, json={"kind": "PROMPT", "version": "v2", "activate": True,
                                          "eval_report": "ai_eval/demo/v2.json"}).status_code == 201
    dup = ai.post(base, headers=h, json={"kind": "PROMPT", "version": "v2"})
    assert dup.status_code == 409 and dup.json()["error"]["code"] == "VERSION_EXISTS"

    items = ai.get(base, headers=h).json()["items"]
    assert [(i["version"], i["active"]) for i in items] == [("v1", False), ("v2", True)]

    req = make_request()
    result = ai.post("/ai/demo/request-summary", headers=login("sal1"), json={"request_code": req["code"]}).json()
    assert result["result"]["versions"]["prompt"] == "v2"

    rb = ai.post(f"{base}/PROMPT/v1/activate", headers=h, json={"reason": "v2 kém hơn trên eval"})
    assert rb.status_code == 200 and rb.json()["active"] is True
    items = ai.get(base, headers=h).json()["items"]
    assert [(i["version"], i["active"]) for i in items] == [("v1", True), ("v2", False)]


def test_usage_report_for_mgr(ai, login, make_request):
    req = make_request()
    result = ai.post("/ai/demo/request-summary", headers=login("sal1"), json={"request_code": req["code"]}).json()
    ai.post(f"/ai/results/{result['result']['code']}/feedback", headers=login("sal1"),
            json={"decision": "ACCEPT", "result_version": 1})
    r = ai.get("/ai/admin/usage", headers=login("mgr1"))
    assert r.status_code == 200
    item = r.json()["items"][0]
    assert item["feature"] == "demo_request_summary" and item["calls"] == 1 and item["accepted"] == 1
    assert ai.get("/ai/admin/usage", headers=login("sal1")).status_code == 403


def test_feedback_rows_are_append_only(ai, login, make_request, ai_conn):
    import sqlite3

    import pytest

    req = make_request()
    code = ai.post("/ai/demo/request-summary", headers=login("sal1"),
                   json={"request_code": req["code"]}).json()["result"]["code"]
    ai.post(f"/ai/results/{code}/feedback", headers=login("sal1"), json={"decision": "REJECT", "result_version": 1})
    with pytest.raises(sqlite3.DatabaseError):
        ai_conn.execute("UPDATE ai_feedback SET decision='ACCEPT'")
    with pytest.raises(sqlite3.DatabaseError):
        ai_conn.execute("DELETE FROM ai_feedback")
