"""MAA-01 chạy qua phiên core thật và dashboard thật."""

from ai_service.analytics.query import FEATURE


def test_current_metric_comes_from_core(ai, core_http, login):
    headers = login("dsp1")
    r = ai.post("/ai/analytics/query", headers=headers, json={"question": "Có bao nhiêu chuyến quá hạn?"})
    assert r.status_code == 200, r.text
    out = r.json()["result"]["output"]
    source = core_http.get("/api/fe2/dashboard/trips_overdue", headers=headers).json()
    assert out["metric"] == source["metric"]
    assert out["value"] == source["value"]
    assert out["items"] == source["items"]
    assert out["source"] == "/api/fe2/dashboard/trips_overdue"


def test_period_metric_requires_range_and_matches_core(ai, core_http, login):
    headers = login("sal1")
    payload = {"question": "Có bao nhiêu yêu cầu mới trong kỳ?"}
    assert ai.post("/ai/analytics/query", headers=headers, json=payload).json()["error"]["code"] == "MAA01_PERIOD_REQUIRED"
    payload.update({"start": "2026-12-01", "end": "2026-12-02"})
    r = ai.post("/ai/analytics/query", headers=headers, json=payload)
    assert r.status_code == 200, r.text
    expected = core_http.get("/api/fe2/dashboard/requests_new", headers=headers,
                             params={"start": payload["start"], "end": payload["end"]}).json()
    assert r.json()["result"]["output"]["value"] == expected["value"]


def test_dates_cannot_be_silently_ignored(ai, login):
    r = ai.post("/ai/analytics/query", headers=login("dsp1"), json={
        "question": "Chuyến quá hạn hôm nay?"})
    assert r.status_code == 422
    assert r.json()["error"]["code"] == "MAA01_PERIOD_UNSUPPORTED"


def test_unsupported_and_out_of_role(ai, login):
    r = ai.post("/ai/analytics/query", headers=login("sal1"),
                json={"question": "Có bao nhiêu chuyến quá hạn?"})
    assert r.status_code == 422
    assert r.json()["error"]["code"] == "MAA01_UNSUPPORTED"
    r = ai.post("/ai/analytics/query", headers=login("adm1"),
                json={"question": "Có bao nhiêu chuyến quá hạn?"})
    assert r.status_code == 403


def test_multiple_metrics_and_customer_filter_are_not_guessed(ai, login):
    headers = login("mgr1")
    for question in ("Cho biết chuyến quá hạn và xe bảo dưỡng?",
                     "Có bao nhiêu chuyến quá hạn của khách ABC?", "Chuyến của ORD-000001 quá hạn không?"):
        r = ai.post("/ai/analytics/query", headers=headers, json={"question": question})
        assert r.status_code == 422, r.text


def test_model_cannot_select_metric_outside_users_allowlist(ai, login, provider):
    provider.on(FEATURE, lambda _: {"metric": "receivables_balance", "interpretation": "Công nợ", "supported": True})
    r = ai.post("/ai/analytics/query", headers=login("dsp1"),
                json={"question": "Có bao nhiêu chuyến quá hạn?"})
    assert r.status_code == 422
    assert r.json()["error"]["code"] == "MAA01_UNSUPPORTED"


def test_bad_model_output_falls_back(ai, login, provider):
    provider.on(FEATURE, lambda _: "not-json")
    r = ai.post("/ai/analytics/query", headers=login("dsp1"),
                json={"question": "Có bao nhiêu chuyến quá hạn?"})
    assert r.status_code == 503
    assert r.json()["error"]["details"]["fallback"] == "MANUAL"


def test_feature_disabled(ai, login):
    toggle = ai.put(f"/ai/admin/features/{FEATURE}", headers=login("adm1"),
                    json={"enabled": False, "reason": "Tạm dừng để kiểm thử"})
    assert toggle.status_code == 200, toggle.text
    r = ai.post("/ai/analytics/query", headers=login("dsp1"),
                json={"question": "Có bao nhiêu chuyến quá hạn?"})
    assert r.status_code == 503
    assert r.json()["error"]["code"] == "AI_FEATURE_DISABLED"
