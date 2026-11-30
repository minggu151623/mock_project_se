"""Job nền: tài liệu dài, dự báo, bản tin. Cùng (kind, job_key) không tạo job trùng (AI-NFR-03)."""

from __future__ import annotations

import sqlite3
from datetime import datetime
from typing import Callable

from .db import next_code, write_tx
from .errors import NotFound
from .store import dumps, loads
from .timeutil import to_db


def enqueue(conn, *, kind: str, job_key: str, payload: dict, created_by: str, now: datetime,
            max_attempts: int = 3) -> tuple[dict, bool]:
    """Trả (job, created). Nếu đã có job cùng khóa đang chờ hoặc chạy thì trả job đó, created=False."""
    try:
        with write_tx(conn):
            code = next_code(conn, "JOB")
            conn.execute(
                "INSERT INTO ai_jobs(code, kind, job_key, payload_json, status, max_attempts, created_by, created_at, "
                "updated_at) VALUES (?, ?, ?, ?, 'QUEUED', ?, ?, ?, ?)",
                (code, kind, job_key, dumps(payload), max_attempts, created_by, to_db(now), to_db(now)),
            )
        return get(conn, code), True
    except sqlite3.IntegrityError:
        row = conn.execute("SELECT code FROM ai_jobs WHERE kind=? AND job_key=? AND status IN ('QUEUED','RUNNING')",
                           (kind, job_key)).fetchone()
        return get(conn, row["code"]), False


def get(conn, code: str) -> dict:
    row = conn.execute("SELECT * FROM ai_jobs WHERE code = ?", (code,)).fetchone()
    if row is None:
        raise NotFound("Không có job này.", details={"code": code})
    return {"code": row["code"], "kind": row["kind"], "job_key": row["job_key"], "payload": loads(row["payload_json"]),
            "status": row["status"], "attempts": row["attempts"], "max_attempts": row["max_attempts"],
            "result": loads(row["result_json"]), "error": row["error"], "created_by": row["created_by"],
            "created_at": row["created_at"], "updated_at": row["updated_at"]}


def run_next(conn, handlers: dict[str, Callable[[dict], dict]], *, now: datetime) -> dict | None:
    """Lấy một job QUEUED và chạy. Lỗi thì xếp lại cho tới khi hết số lần thử."""
    with write_tx(conn):
        row = conn.execute("SELECT * FROM ai_jobs WHERE status='QUEUED' AND kind IN (%s) ORDER BY id LIMIT 1"
                           % ",".join("?" * len(handlers)), list(handlers)).fetchone() if handlers else None
        if row is None:
            return None
        conn.execute("UPDATE ai_jobs SET status='RUNNING', attempts=attempts+1, updated_at=? WHERE code=?",
                     (to_db(now), row["code"]))
    code = row["code"]
    try:
        result = handlers[row["kind"]](loads(row["payload_json"]))
    except Exception as exc:  # job lỗi không làm dừng worker
        attempts = row["attempts"] + 1
        status = "QUEUED" if attempts < row["max_attempts"] else "FAILED"
        with write_tx(conn):
            conn.execute("UPDATE ai_jobs SET status=?, error=?, updated_at=? WHERE code=?",
                         (status, type(exc).__name__ + ": " + str(exc)[:300], to_db(now), code))
        return get(conn, code)
    with write_tx(conn):
        conn.execute("UPDATE ai_jobs SET status='DONE', result_json=?, error=NULL, updated_at=? WHERE code=?",
                     (dumps(result), to_db(now), code))
    return get(conn, code)
