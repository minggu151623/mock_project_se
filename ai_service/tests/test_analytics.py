"""MAA-01 chạy qua phiên core thật và dashboard thật."""

from ai_service.analytics.query import FEATURE
import json
from pathlib import Path

import pytest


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
    assert "UNASSIGNED" in out["definition"]
    assert "không lọc theo ngày" in out["time_scope"]


def test_catalog_matches_core_permissions_and_definitions(ai, core_http, login):
    from backend.fe2_reports import METRICS
    from ai_service.analytics.metrics import DEFINITIONS

    assert set(DEFINITIONS) == set(METRICS)
    for username in ("sal1", "dsp1", "mgr1"):
        headers = login(username)
        response = ai.get("/ai/analytics/query/metrics", headers=headers)
        assert response.status_code == 200, response.text
        metrics = response.json()["metrics"]
        reference = core_http.get("/api/fe2/dashboard", headers=headers).json()["metrics"]
        assert {m["metric"] for m in metrics} == {m["metric"] for m in reference}
        assert all(m["definition"] and m["time_scope"] for m in metrics)
        assert all("value" not in m for m in metrics)
    assert ai.get("/ai/analytics/query/metrics", headers=login("adm1")).status_code == 403
    assert ai.get("/ai/analytics/query/metrics").status_code == 401


def test_ambiguous_query_can_be_clarified_without_recording_a_guessed_result(ai, login, ai_conn):
    headers = login("mgr1")
    response = ai.post("/ai/analytics/query", headers=headers, json={"question": "Có bao nhiêu chuyến?"})
    assert response.status_code == 422
    error = response.json()["error"]
    assert error["code"] == "MAA01_CLARIFICATION_REQUIRED"
    candidates = error["details"]["candidates"]
    assert {m["metric"] for m in candidates} == {"trips_active", "trips_overdue"}
    assert ai_conn.execute("SELECT COUNT(*) FROM ai_results WHERE feature=?", (FEATURE,)).fetchone()[0] == 0
    choice = next(m for m in candidates if m["metric"] == "trips_overdue")
    response = ai.post("/ai/analytics/query", headers=headers, json={"question": f"Cho biết {choice['title']}"})
    assert response.status_code == 200, response.text
    assert response.json()["result"]["output"]["metric"] == choice["metric"]


def test_model_candidates_are_deduplicated_and_scoped(ai, login, provider):
    provider.on(FEATURE, lambda _: {"metric": "trips_active", "interpretation": "Không dùng nội dung model",
        "supported": True, "candidates": ["receivables_balance", "trips_overdue", "trips_overdue", "made_up"]})
    response = ai.post("/ai/analytics/query", headers=login("dsp1"), json={"question": "Cho biết số chuyến"})
    assert response.status_code == 422
    options = response.json()["error"]["details"]["candidates"]
    assert [m["metric"] for m in options] == ["trips_overdue"]
    assert options[0]["title"] == "Chuyến quá hạn"


def test_unambiguous_order_processing_alias_uses_core_metric(ai, core_http, login, provider):
    provider.on(FEATURE, lambda _: {"metric": "", "interpretation": "Cần làm rõ", "supported": False,
                                    "candidates": ["orders_confirmed", "orders_in_progress"]})
    headers = login("mgr1")
    response = ai.post("/ai/analytics/query", headers=headers,
                       json={"question": "Hiện có mấy đơn đang xử lý?"})
    assert response.status_code == 200, response.text
    output = response.json()["result"]["output"]
    reference = core_http.get("/api/fe2/dashboard/orders_in_progress", headers=headers).json()
    assert output["metric"] == "orders_in_progress"
    assert output["value"] == reference["value"]
    for question in ("Hiện có mấy đơn đang xử lý và chờ thực hiện?",
                     "Hiện có mấy đơn đang xử lý của khách ABC?"):
        response = ai.post("/ai/analytics/query", headers=headers, json={"question": question})
        assert response.status_code == 422


def test_only_unauthorized_candidates_never_return_a_value(ai, login, provider):
    provider.on(FEATURE, lambda _: {"metric": "trips_active", "interpretation": "", "supported": True,
                                    "candidates": ["receivables_balance"]})
    response = ai.post("/ai/analytics/query", headers=login("dsp1"), json={"question": "Cho biết số chuyến"})
    assert response.status_code == 422
    details = response.json()["error"]["details"]
    assert "receivables_balance" not in details["available_metrics"]


@pytest.mark.parametrize("body,fields", [
    ({"question": "Cho biết yêu cầu mới trong kỳ"}, ["start", "end"]),
    ({"question": "Cho biết yêu cầu mới", "start": "2026-12-01"}, ["start", "end"]),
    ({"question": "Cho biết yêu cầu mới", "start": "2026-12-02", "end": "2026-12-01"}, ["start"]),
])
def test_date_errors_identify_fields(ai, login, body, fields):
    response = ai.post("/ai/analytics/query", headers=login("sal1"), json=body)
    assert response.status_code == 422
    details = response.json()["error"]["details"]
    assert details.get("fields", [details.get("field")]) == fields


@pytest.mark.parametrize("question", [
    "Đơn có nguy cơ trễ hôm nay", "Nợ quá hạn trên 7 ngày", "Xe có lịch liền nhau quá sát",
])
def test_srs_examples_outside_dashboard_do_not_drop_filters(ai, login, provider, question):
    # Even a model that guesses a valid metric cannot override these unsupported constraints.
    provider.on(FEATURE, lambda _: {"metric": "receivables_overdue", "interpretation": "", "supported": True})
    response = ai.post("/ai/analytics/query", headers=login("mgr1"), json={
        "question": question, "start": "2026-12-01", "end": "2026-12-02"})
    assert response.status_code == 422


def test_sixty_case_offline_baseline(ai, core_http, login, clock, make_request):
    """Report fake-provider coverage honestly; accepted answers must match Core exactly."""
    make_request()
    cases = [json.loads(line) for line in (Path(__file__).resolve().parents[2] /
             "ai_eval/analytics/cases.jsonl").read_text(encoding="utf-8").splitlines()]
    headers = login("mgr1")
    matched, declined = 0, []
    for index, case in enumerate(cases):
        clock.advance(seconds=7)
        body = {key: case[key] for key in ("question", "start", "end")}
        response = ai.post("/ai/analytics/query", headers=headers, json=body)
        if response.status_code == 422:
            declined.append(index + 1)
            continue
        assert response.status_code == 200, response.text
        output = response.json()["result"]["output"]
        assert output["metric"] == case["metric"], case
        assert (output["start"], output["end"]) == (case["start"], case["end"]), case
        reference = core_http.get(f"/api/fe2/dashboard/{case['metric']}", headers=headers,
            params={key: case[key] for key in ("start", "end") if case[key]}).json()
        assert output["value"] == reference["value"], case
        assert output["items"] == reference["items"], case
        matched += 1
    assert len(cases) >= 60
    assert matched >= 40  # Exact names and unaccented names; paraphrases require a real model eval.
    print(f"MAA01 fake baseline: {matched}/{len(cases)} correct with Core, declined cases: {declined}")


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
