"""Persistent run state and bounded retries for synchronous OCR requests."""

from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta

from ..db import next_code, write_tx
from ..errors import Conflict, NotFound
from ..timeutil import to_db

MAX_ATTEMPTS = 3


def start(conn: sqlite3.Connection, *, source_ref: str, username: str,
          prompt_version: str, rule_version: str, now: datetime,
          request_key: str | None = None, request_fingerprint: str | None = None) -> dict:
    with write_tx(conn):
        if request_key is not None:
            existing = conn.execute(
                "SELECT * FROM idp_processing_runs WHERE username=? AND request_key=?",
                (username, request_key),
            ).fetchone()
            if existing is not None:
                if existing["request_fingerprint"] != request_fingerprint:
                    raise Conflict("Idempotency-Key đã được dùng cho dữ liệu khác.",
                                   code="IDEMPOTENCY_KEY_REUSED")
                return {**_dict(existing), "replay": True}
        stale_before = to_db(now - timedelta(minutes=15))
        running = conn.execute(
            "SELECT code,created_at FROM idp_processing_runs WHERE source_ref=? AND username=? "
            "AND prompt_version=? AND rule_version=? AND status='RUNNING'",
            (source_ref, username, prompt_version, rule_version),
        ).fetchone()
        if running:
            if running["created_at"] > stale_before:
                raise Conflict("Chứng từ đang được phân tích.", code="IDP_RUN_IN_PROGRESS",
                               details={"run_code": running["code"]})
            conn.execute(
                "UPDATE idp_processing_runs SET status='FAILED',error_code='RUN_STALE_TIMEOUT',finished_at=? "
                "WHERE code=? AND status='RUNNING'", (to_db(now), running["code"]),
            )
        failed = conn.execute(
            "SELECT COUNT(*) FROM idp_processing_runs WHERE source_ref=? AND username=? "
            "AND prompt_version=? AND rule_version=? AND status='FAILED'",
            (source_ref, username, prompt_version, rule_version),
        ).fetchone()[0]
        if failed >= MAX_ATTEMPTS:
            raise Conflict("Đã hết số lần thử cho phiên bản pipeline này.", code="IDP_RETRY_LIMIT",
                           details={"max_attempts": MAX_ATTEMPTS, "allow_rerun_after_pipeline_change": True})
        code = next_code(conn, "IDPR")
        conn.execute(
            "INSERT INTO idp_processing_runs(code,source_ref,username,request_key,request_fingerprint,"
            "prompt_version,rule_version,attempt_no,status,created_at) "
            "VALUES (?,?,?,?,?,?,?,?,'RUNNING',?)",
            (code, source_ref, username, request_key, request_fingerprint, prompt_version,
             rule_version, failed + 1, to_db(now)),
        )
        row = conn.execute("SELECT * FROM idp_processing_runs WHERE code=?", (code,)).fetchone()
    return _dict(row)


def finish(conn: sqlite3.Connection, code: str, *, now: datetime,
           result_code: str | None = None, error_code: str | None = None) -> dict:
    status = "SUCCEEDED" if result_code else "FAILED"
    with write_tx(conn):
        cursor = conn.execute(
            "UPDATE idp_processing_runs SET status=?, result_code=?, error_code=?, finished_at=? "
            "WHERE code=? AND status='RUNNING'",
            (status, result_code, error_code, to_db(now), code),
        )
        if cursor.rowcount != 1:
            raise Conflict("Trạng thái lần chạy đã được chốt.", code="IDP_RUN_ALREADY_FINISHED")
        row = conn.execute("SELECT * FROM idp_processing_runs WHERE code=?", (code,)).fetchone()
    return _dict(row)


def get_for_source(conn: sqlite3.Connection, *, source_ref: str, username: str) -> list[dict]:
    rows = conn.execute(
        "SELECT * FROM idp_processing_runs WHERE source_ref=? AND username=? ORDER BY id DESC",
        (source_ref, username),
    ).fetchall()
    return [_dict(row) for row in rows]


def get(conn: sqlite3.Connection, code: str) -> dict:
    row = conn.execute("SELECT * FROM idp_processing_runs WHERE code=?", (code,)).fetchone()
    if row is None:
        raise NotFound("Không tìm thấy lần chạy IDP.", details={"code": code})
    return _dict(row)


def _dict(row) -> dict:
    return {"code": row["code"], "source_ref": row["source_ref"], "username": row["username"],
            "request_key": row["request_key"],
            "prompt_version": row["prompt_version"], "rule_version": row["rule_version"],
            "attempt_no": row["attempt_no"], "status": row["status"],
            "result_code": row["result_code"], "error_code": row["error_code"],
            "created_at": row["created_at"], "finished_at": row["finished_at"]}
