"""Đọc/ghi dữ liệu riêng của AI: cấu hình, kết quả, feedback, mức dùng model, audit."""

from __future__ import annotations

import json
from datetime import datetime, timedelta

from . import features
from .db import next_code, write_tx
from .errors import Conflict, NotFound, ValidationFailed
from .timeutil import to_db


def dumps(value) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, default=str)


def loads(value):
    return None if value is None else json.loads(value)


def audit(conn, *, actor: str, action: str, target: str, before=None, after=None, reason=None, now: datetime):
    conn.execute(
        "INSERT INTO ai_audit(actor, action, target, before_json, after_json, reason, created_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?)",
        (actor, action, target, dumps(before), dumps(after), reason, to_db(now)),
    )


# ---------- Bật/tắt tính năng ----------


def feature_enabled(conn, name: str) -> bool:
    spec = features.get(name)
    row = conn.execute("SELECT enabled FROM feature_flags WHERE feature = ?", (name,)).fetchone()
    return spec.default_enabled if row is None else bool(row["enabled"])


def list_features(conn, roles: frozenset[str] | None = None) -> list[dict]:
    out = []
    for spec in features.FEATURES.values():
        if roles is not None and not (spec.roles & roles):
            continue
        out.append({
            "name": spec.name, "title": spec.title, "owner": spec.owner,
            "roles": sorted(spec.roles), "automation_level": spec.automation_level,
            "enabled": feature_enabled(conn, spec.name),
        })
    return out


def set_feature(conn, name: str, *, enabled: bool, reason: str, actor: str, now: datetime) -> dict:
    features.get(name)
    with write_tx(conn):
        before = feature_enabled(conn, name)
        conn.execute(
            "INSERT INTO feature_flags(feature, enabled, reason, updated_by, updated_at) VALUES (?, ?, ?, ?, ?) "
            "ON CONFLICT(feature) DO UPDATE SET enabled=excluded.enabled, reason=excluded.reason, "
            "updated_by=excluded.updated_by, updated_at=excluded.updated_at",
            (name, int(enabled), reason, actor, to_db(now)),
        )
        audit(conn, actor=actor, action="FEATURE_TOGGLE", target=name,
              before={"enabled": before}, after={"enabled": enabled}, reason=reason, now=now)
    return {"feature": name, "enabled": enabled}


# ---------- Phiên bản prompt/model/index ----------


def register_version(conn, *, feature: str, kind: str, version: str, payload: dict, actor: str,
                     now: datetime, activate: bool = False, eval_report: str | None = None) -> dict:
    features.get(feature)
    with write_tx(conn):
        exists = conn.execute(
            "SELECT 1 FROM component_versions WHERE feature=? AND kind=? AND version=?",
            (feature, kind, version)).fetchone()
        if exists:
            raise Conflict("Phiên bản này đã có. Đặt số phiên bản mới thay vì sửa bản cũ.",
                           code="VERSION_EXISTS", details={"version": version})
        conn.execute(
            "INSERT INTO component_versions(feature, kind, version, payload_json, eval_report, created_by, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (feature, kind, version, dumps(payload), eval_report, actor, to_db(now)),
        )
        audit(conn, actor=actor, action="VERSION_REGISTER", target=f"{feature}/{kind}",
              after={"version": version}, now=now)
    if activate:
        activate_version(conn, feature=feature, kind=kind, version=version, actor=actor,
                         reason="Kích hoạt khi đăng ký", now=now)
    return get_version(conn, feature, kind, version)


def activate_version(conn, *, feature: str, kind: str, version: str, actor: str, reason: str,
                     now: datetime) -> dict:
    with write_tx(conn):
        target = conn.execute(
            "SELECT * FROM component_versions WHERE feature=? AND kind=? AND version=?",
            (feature, kind, version)).fetchone()
        if target is None:
            raise NotFound("Không có phiên bản này.", details={"feature": feature, "kind": kind, "version": version})
        current = conn.execute(
            "SELECT version FROM component_versions WHERE feature=? AND kind=? AND active=1",
            (feature, kind)).fetchone()
        conn.execute("UPDATE component_versions SET active=0 WHERE feature=? AND kind=? AND active=1", (feature, kind))
        conn.execute("UPDATE component_versions SET active=1 WHERE id=?", (target["id"],))
        audit(conn, actor=actor, action="VERSION_ACTIVATE", target=f"{feature}/{kind}",
              before={"version": current["version"] if current else None}, after={"version": version},
              reason=reason, now=now)
    return get_version(conn, feature, kind, version)


def get_version(conn, feature: str, kind: str, version: str) -> dict:
    row = conn.execute("SELECT * FROM component_versions WHERE feature=? AND kind=? AND version=?",
                       (feature, kind, version)).fetchone()
    return _version_dict(row)


def active_versions(conn, feature: str) -> dict[str, dict]:
    rows = conn.execute("SELECT * FROM component_versions WHERE feature=? AND active=1", (feature,)).fetchall()
    return {r["kind"]: _version_dict(r) for r in rows}


def list_versions(conn, feature: str) -> list[dict]:
    rows = conn.execute("SELECT * FROM component_versions WHERE feature=? ORDER BY kind, id", (feature,)).fetchall()
    return [_version_dict(r) for r in rows]


def _version_dict(row) -> dict:
    return {"feature": row["feature"], "kind": row["kind"], "version": row["version"],
            "payload": loads(row["payload_json"]), "eval_report": row["eval_report"],
            "active": bool(row["active"]), "created_by": row["created_by"], "created_at": row["created_at"]}


# ---------- Kết quả và feedback ----------


def record_result(conn, *, feature: str, subject_ref: str, subject_version: int | None, username: str,
                  versions: dict, input_ref: dict, output: dict, now: datetime) -> dict:
    with write_tx(conn):
        code = next_code(conn, "AIR")
        conn.execute(
            "INSERT INTO ai_results(code, feature, subject_ref, subject_version, username, versions_json, "
            "input_ref_json, output_json, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (code, feature, subject_ref, subject_version, username, dumps(versions), dumps(input_ref),
             dumps(output), to_db(now)),
        )
    return get_result(conn, code)


def get_result(conn, code: str) -> dict:
    row = conn.execute("SELECT * FROM ai_results WHERE code = ?", (code,)).fetchone()
    if row is None:
        raise NotFound("Không có kết quả AI này.", details={"code": code})
    fb = conn.execute("SELECT * FROM ai_feedback WHERE result_code = ? ORDER BY id", (code,)).fetchall()
    return {
        "code": row["code"], "feature": row["feature"], "subject_ref": row["subject_ref"],
        "subject_version": row["subject_version"], "username": row["username"],
        "versions": loads(row["versions_json"]), "input_ref": loads(row["input_ref_json"]),
        "output": loads(row["output_json"]), "status": row["status"],
        "result_version": row["result_version"], "created_at": row["created_at"],
        "feedback": [{"decision": f["decision"], "result_version": f["result_version"],
                      "corrected": loads(f["corrected_json"]), "comment": f["comment"],
                      "username": f["username"], "created_at": f["created_at"]} for f in fb],
    }


def add_feedback(conn, code: str, *, decision: str, result_version: int, corrected: dict | None,
                 comment: str | None, username: str, now: datetime) -> dict:
    if decision == "EDIT" and not corrected:
        raise ValidationFailed("Sửa kết quả thì cần gửi bản đã sửa.", details={"field": "corrected"})
    if decision != "EDIT" and corrected is not None:
        raise ValidationFailed("Chỉ gửi bản đã sửa khi chọn Sửa.", details={"field": "corrected"})
    with write_tx(conn):
        row = conn.execute("SELECT * FROM ai_results WHERE code = ?", (code,)).fetchone()
        if row is None:
            raise NotFound("Không có kết quả AI này.", details={"code": code})
        if row["username"] != username:
            raise Conflict("Chỉ người tạo kết quả mới gửi feedback cho kết quả này.", code="NOT_RESULT_OWNER")
        corrected_json = dumps(corrected) if corrected is not None else None
        duplicate = conn.execute(
            "SELECT 1 FROM ai_feedback WHERE result_code=? AND result_version=? AND decision=? "
            "AND corrected_json IS ? AND comment IS ? AND username=? LIMIT 1",
            (code, result_version, decision, corrected_json, comment, username),
        ).fetchone()
        if duplicate:
            return get_result(conn, code)
        if row["result_version"] != result_version:
            raise Conflict("Kết quả đã thay đổi. Tải lại trước khi phản hồi.", code="VERSION_CONFLICT",
                           details={"current_version": row["result_version"]})
        status = {"ACCEPT": "ACCEPTED", "EDIT": "EDITED", "REJECT": "REJECTED"}[decision]
        conn.execute(
            "INSERT INTO ai_feedback(result_code, result_version, decision, corrected_json, comment, username, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (code, result_version, decision, corrected_json, comment, username, to_db(now)),
        )
        conn.execute("UPDATE ai_results SET status=?, result_version=result_version+1 WHERE code=?", (status, code))
    return get_result(conn, code)


# ---------- Mức dùng model ----------


def record_usage(conn, *, feature: str, username: str, provider: str, model: str, input_tokens: int,
                 output_tokens: int, cost_micro_usd: int, latency_ms: int, outcome: str, now: datetime,
                 prompt_version: str | None = None) -> None:
    with write_tx(conn):
        conn.execute(
            "INSERT INTO llm_usage(feature, username, provider, model, prompt_version, input_tokens, output_tokens, cost_micro_usd, "
            "latency_ms, outcome, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (feature, username, provider, model, prompt_version, input_tokens, output_tokens, cost_micro_usd,
             latency_ms, outcome, to_db(now)),
        )


def tokens_used_since(conn, username: str, since: datetime) -> int:
    row = conn.execute(
        "SELECT COALESCE(SUM(input_tokens + output_tokens), 0) FROM llm_usage WHERE username=? AND created_at>=?",
        (username, to_db(since))).fetchone()
    return int(row[0])


def feedback_summary(conn, *, since: datetime) -> list[dict]:
    """Feedback events by feature, including features without model calls.

    Events are not unique results or a model accuracy measurement.
    """
    return [dict(r) for r in conn.execute(
        "SELECT r.feature, SUM(f.decision='ACCEPT') AS accepted, SUM(f.decision='EDIT') AS edited, "
        "SUM(f.decision='REJECT') AS rejected FROM ai_feedback f JOIN ai_results r ON r.code=f.result_code "
        "WHERE f.created_at >= ? GROUP BY r.feature ORDER BY r.feature", (to_db(since),)).fetchall()]


def usage_summary(conn, *, since: datetime) -> list[dict]:
    rows = conn.execute(
        "SELECT feature, model, COUNT(*) AS calls, SUM(input_tokens) AS input_tokens, "
        "SUM(output_tokens) AS output_tokens, SUM(cost_micro_usd) AS cost_micro_usd, "
        "SUM(CASE WHEN outcome != 'OK' THEN 1 ELSE 0 END) AS errors, MAX(latency_ms) AS max_latency_ms "
        "FROM llm_usage WHERE created_at >= ? GROUP BY feature, model ORDER BY feature",
        (to_db(since),)).fetchall()
    feedback = {r["feature"]: r for r in feedback_summary(conn, since=since)}
    out = []
    for r in rows:
        item = dict(r)
        fb = feedback.get(r["feature"], {})
        item.update({k: int(fb.get(k) or 0) for k in ("accepted", "edited", "rejected")})
        out.append(item)
    return out


def day_start(now: datetime) -> datetime:
    return now.replace(hour=0, minute=0, second=0, microsecond=0)


def minute_ago(now: datetime) -> datetime:
    return now - timedelta(minutes=1)
