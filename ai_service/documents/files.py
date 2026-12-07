"""Kho tệp riêng của AI3; xác thực bằng chữ ký nội dung, không tin MIME client."""

from __future__ import annotations

import hashlib
import re
import sqlite3
import uuid
from datetime import datetime
from pathlib import Path

from ..db import next_code, write_tx
from ..auth import CROSS_USER_READERS
from ..errors import NotFound, ValidationFailed
from ..timeutil import to_db

MAX_BYTES = 5 * 1024 * 1024
SIGNATURES = (
    (b"%PDF-", "application/pdf", ".pdf"),
    (b"\x89PNG\r\n\x1a\n", "image/png", ".png"),
    (b"\xff\xd8\xff", "image/jpeg", ".jpg"),
)
EXTENSIONS = {".pdf": {".pdf"}, ".png": {".png"}, ".jpg": {".jpg", ".jpeg"}}
DANGEROUS_EXTENSIONS = {"exe", "bat", "cmd", "sh", "php", "js", "jsp", "html", "htm", "svg", "py"}


def sniff(data: bytes) -> tuple[str, str] | None:
    return next(((mime, ext) for magic, mime, ext in SIGNATURES if data.startswith(magic)), None)


def _safe_filename(filename: str) -> str:
    basename = Path(filename or "chung-tu").name
    return re.sub(r"[^\w.() -]+", "_", basename, flags=re.UNICODE).strip(" .")[:180] or "chung-tu"


def validate_file(filename: str, data: bytes) -> tuple[str, str]:
    if not data:
        raise ValidationFailed("Tệp rỗng.", details={"field": "file"})
    if len(data) > MAX_BYTES:
        raise ValidationFailed("Tệp vượt quá 5 MB.", details={"field": "file"})
    name = _safe_filename(filename).lower()
    parts = name.split(".")
    if len(parts) > 2 and any(part in DANGEROUS_EXTENSIONS for part in parts[1:-1]):
        raise ValidationFailed("Tên tệp có phần mở rộng không an toàn.", details={"field": "file"})
    sniffed = sniff(data)
    extension = Path(name).suffix
    if sniffed is None or extension not in EXTENSIONS or extension not in EXTENSIONS[sniffed[1]]:
        raise ValidationFailed("Chỉ nhận PDF, JPG hoặc PNG hợp lệ.", details={"field": "file"})
    if any(marker in data[:65536].lower() for marker in (b"<script", b"javascript:", b"<?php")):
        raise ValidationFailed("Tệp chứa nội dung kịch bản không an toàn.", details={"field": "file"})
    return sniffed


def save(conn: sqlite3.Connection, files_dir: str, *, filename: str, data: bytes,
         username: str, now: datetime) -> dict:
    mime_type, extension = validate_file(filename, data)
    stored_name = uuid.uuid4().hex + extension
    folder = Path(files_dir) / "idp"
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / stored_name
    path.write_bytes(data)
    try:
        with write_tx(conn):
            # A retried multipart upload by the same owner returns the existing file.
            # BEGIN IMMEDIATE serializes this check with the insert below.
            existing = conn.execute(
                "SELECT code FROM idp_documents WHERE uploaded_by=? AND sha256=?",
                (username, hashlib.sha256(data).hexdigest()),
            ).fetchone()
            if existing is not None:
                path.unlink(missing_ok=True)
                return get(conn, existing["code"], username=username)
            code = next_code(conn, "IDP")
            conn.execute(
                "INSERT INTO idp_documents(code, uploaded_by, original_name, stored_name, content_type, "
                "size_bytes, sha256, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (code, username, _safe_filename(filename), stored_name, mime_type, len(data),
                 hashlib.sha256(data).hexdigest(), to_db(now)),
            )
    except BaseException:
        path.unlink(missing_ok=True)
        raise
    return get(conn, code, username=username)


def get(conn: sqlite3.Connection, code: str, *, username: str, roles: frozenset[str] = frozenset()) -> dict:
    row = conn.execute("SELECT * FROM idp_documents WHERE code=?", (code,)).fetchone()
    if row is None or (row["uploaded_by"] != username and not (roles & CROSS_USER_READERS)):
        raise NotFound("Không tìm thấy chứng từ AI.", details={"code": code})
    return {"code": row["code"], "uploaded_by": row["uploaded_by"], "original_name": row["original_name"],
            "content_type": row["content_type"], "size_bytes": row["size_bytes"], "sha256": row["sha256"],
            "created_at": row["created_at"], "stored_name": row["stored_name"]}


def load(conn: sqlite3.Connection, files_dir: str, code: str, *, username: str,
         roles: frozenset[str] = frozenset()) -> tuple[dict, bytes]:
    doc = get(conn, code, username=username, roles=roles)
    path = Path(files_dir) / "idp" / doc["stored_name"]
    if not path.is_file():
        raise NotFound("Tệp chứng từ không còn trong kho AI.", details={"code": code})
    return doc, path.read_bytes()
