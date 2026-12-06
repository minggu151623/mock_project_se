"""MAA-05: report rights, time window, and non-duplicated feedback."""

from datetime import timedelta

from ai_service import store
from ai_service.analytics.quality import percentile95


def test_usage_rights_and_days(ai, login):
    for name in ("adm1", "mgr1"):
        response = ai.get("/ai/admin/usage?days=90", headers=login(name))
        assert response.status_code == 200
        assert response.json() == {"since_days": 90, "items": [], "feedback_items": []}
    for name in ("sal1", "dsp1"):
        assert ai.get("/ai/admin/usage", headers=login(name)).status_code == 403
    for days in (0, 91):
        assert ai.get(f"/ai/admin/usage?days={days}", headers=login("adm1")).status_code == 422


def test_feedback_is_once_per_feature_and_can_exist_without_usage(ai, login, ai_conn, clock):
    now = clock()
    for model, tokens, outcome in (("a", 100, "OK"), ("b", 200, "ERROR")):
        store.record_usage(ai_conn, feature="multi", username="sal1", provider="fake", model=model,
                           input_tokens=tokens, output_tokens=10, cost_micro_usd=tokens * 2,
                           latency_ms=tokens, outcome=outcome, now=now)
    for feature, decision in (("multi", "ACCEPT"), ("multi", "REJECT"), ("no_model", "EDIT")):
        result = store.record_result(ai_conn, feature=feature, subject_ref="sample", subject_version=None,
                                     username="sal1", versions={}, input_ref={}, output={}, now=now)
        store.add_feedback(ai_conn, result["code"], decision=decision, result_version=1,
                           corrected={"value": "fixed"} if decision == "EDIT" else None,
                           comment=None, username="sal1", now=now)
    data = ai.get("/ai/admin/usage?days=1", headers=login("mgr1")).json()
    assert sum(r["calls"] for r in data["items"]) == 2
    assert sum(r["input_tokens"] for r in data["items"]) == 300
    assert sum(r["errors"] for r in data["items"]) == 1
    assert {r["model"] for r in data["items"]} == {"a", "b"}
    assert data["feedback_items"] == [
        {"feature": "multi", "accepted": 1, "edited": 0, "rejected": 1},
        {"feature": "no_model", "accepted": 0, "edited": 1, "rejected": 0},
    ]
    # Legacy row fields remain repeated for compatibility; clients use feedback_items.
    assert all(r["accepted"] == 1 for r in data["items"])
    clock.advance(days=2)
    expired = ai.get("/ai/admin/usage?days=1", headers=login("adm1")).json()
    assert expired["items"] == [] and expired["feedback_items"] == []


def test_quality_report_versions_p95_feedback_and_missing_eval(ai, login, ai_conn, clock):
    from ai_service.analytics.query import FEATURE

    now = clock()
    for index in range(20):
        store.record_usage(ai_conn, feature=FEATURE, username="mgr1", provider="fake", model="m",
                           prompt_version="prompt-v2", input_tokens=10, output_tokens=2,
                           cost_micro_usd=5, latency_ms=9000 if index >= 18 else 100,
                           outcome="ERROR" if index >= 18 else "OK", now=now)
    store.record_usage(ai_conn, feature=FEATURE, username="mgr1", provider="fake", model="m",
                       input_tokens=1, output_tokens=1, cost_micro_usd=1,
                       latency_ms=200, outcome="OK", now=now)
    for index in range(10):
        result = store.record_result(ai_conn, feature=FEATURE, subject_ref=str(index),
                                     subject_version=None, username="mgr1",
                                     versions={"prompt": "prompt-v2"}, input_ref={}, output={}, now=now)
        store.add_feedback(ai_conn, result["code"], decision="REJECT" if index >= 8 else "ACCEPT",
                           result_version=1, corrected=None, comment=None, username="mgr1", now=now)
    store.register_version(ai_conn, feature=FEATURE, kind="PROMPT", version="prompt-v2",
                           payload={}, actor="adm1", now=now, activate=True, eval_report=None)
    report = ai.get("/ai/analytics/quality?days=1", headers=login("mgr1"))
    assert report.status_code == 200, report.text
    data = report.json()
    current = next(row for row in data["model_rows"] if row["prompt_version"] == "prompt-v2")
    old = next(row for row in data["model_rows"] if row["prompt_version"] is None)
    assert current["calls"] == 20 and current["p95_latency_ms"] == 9000
    assert current["alerts"] == ["MODEL_ERROR_RATE", "MODEL_P95_LATENCY"]
    assert old["calls"] == 1
    assert data["business_rows"] == [{"feature": FEATURE, "prompt_version": "prompt-v2",
        "accepted": 8, "edited": 0, "rejected": 2, "feedback_count": 10,
        "alerts": ["BUSINESS_REJECT_RATE"]}]
    assert data["missing_eval"] == [{"feature": FEATURE, "kind": "PROMPT", "version": "prompt-v2"}]
    assert ai.get("/ai/analytics/quality", headers=login("adm1")).status_code == 200
    assert ai.get("/ai/analytics/quality", headers=login("sal1")).status_code == 403
    assert percentile95([1] * 19 + [100]) == 1


def test_existing_ai_database_adds_nullable_prompt_version():
    from ai_service.db import SCHEMA, connect, init_db

    conn = connect(":memory:")
    old_schema = SCHEMA.read_text(encoding="utf-8").replace("    prompt_version TEXT,\n", "", 1)
    conn.executescript(old_schema)
    conn.execute("INSERT INTO llm_usage(feature,username,provider,model,input_tokens,output_tokens,"
                 "cost_micro_usd,latency_ms,outcome,created_at) VALUES (?,?,?,?,?,?,?,?,?,?)",
                 ("old", "mgr1", "fake", "m", 0, 0, 0, 100, "OK", "2026-12-01T00:00:00Z"))
    init_db(conn)
    init_db(conn)
    row = conn.execute("SELECT prompt_version FROM llm_usage").fetchone()
    assert row["prompt_version"] is None
    conn.close()
