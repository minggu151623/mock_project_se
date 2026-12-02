"""MAA-05: report rights, time window, and non-duplicated feedback."""

from datetime import timedelta

from ai_service import store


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
