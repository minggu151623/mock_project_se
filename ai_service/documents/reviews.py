"""Human-reviewed AI3 notes stored append-only in the AI database, never in core."""

from __future__ import annotations

import hashlib
import sqlite3
from datetime import datetime

from .. import store
from ..db import next_code, write_tx
from ..errors import Conflict, NotFound, ValidationFailed
from ..timeutil import to_db


def save_internal_note(conn: sqlite3.Connection, *, document_code: str, result_code: str,
                       username: str, summary_points: list[dict], now: datetime) -> dict:
    result = store.get_result(conn, result_code)
    if result["feature"] != "ai3_document_processing" or result["username"] != username:
        raise NotFound("Không tìm thấy kết quả AI3 để tạo ghi chú.", details={"code": result_code})
    if result["input_ref"].get("document_ref") != document_code:
        raise Conflict("Kết quả không thuộc chứng từ này.", code="DOCUMENT_RESULT_MISMATCH")
    if not summary_points:
        raise ValidationFailed("Cần ít nhất một ý tóm tắt đã duyệt.", details={"field": "summary_points"})

    grounded_sources = [
        point.get("source") for point in result["output"].get("summary_points", [])
        if point.get("source")
    ]
    for point in summary_points:
        if point.get("source") not in grounded_sources:
            raise ValidationFailed("Mỗi ý ghi chú phải giữ vùng nguồn từ kết quả AI3.",
                                   details={"field": "summary_points"})

    note_json = store.dumps(summary_points)
    digest = hashlib.sha256(note_json.encode("utf-8")).hexdigest()
    with write_tx(conn):
        row = conn.execute(
            "SELECT * FROM idp_internal_notes WHERE result_code=? AND created_by=? AND content_sha256=?",
            (result_code, username, digest),
        ).fetchone()
        if row:
            return _note_dict(row)
        code = next_code(conn, "IDN")
        conn.execute(
            "INSERT INTO idp_internal_notes(code,document_code,result_code,created_by,note_json,content_sha256,created_at) "
            "VALUES (?,?,?,?,?,?,?)",
            (code, document_code, result_code, username, note_json, digest, to_db(now)),
        )
        store.audit(conn, actor=username, action="IDP_REVIEW_NOTE_CREATE", target=code,
                    after={"document_code": document_code, "result_code": result_code,
                           "content_sha256": digest}, now=now)
        row = conn.execute("SELECT * FROM idp_internal_notes WHERE code=?", (code,)).fetchone()
    return _note_dict(row)


def list_internal_notes(conn: sqlite3.Connection, document_code: str) -> list[dict]:
    rows = conn.execute(
        "SELECT * FROM idp_internal_notes WHERE document_code=? ORDER BY id", (document_code,)
    ).fetchall()
    return [_note_dict(row) for row in rows]


def _note_dict(row) -> dict:
    return {"code": row["code"], "document_code": row["document_code"],
            "result_code": row["result_code"], "created_by": row["created_by"],
            "summary_points": store.loads(row["note_json"]), "created_at": row["created_at"]}
