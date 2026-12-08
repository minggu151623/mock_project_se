"""SQLite riêng của dịch vụ AI. Không mở file DB của core."""

from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from pathlib import Path

SCHEMA = Path(__file__).with_name("schema.sql")


def connect(path: str) -> sqlite3.Connection:
    if path != ":memory:":
        Path(path).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, isolation_level=None, check_same_thread=False, timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA journal_mode = WAL")
    return conn


def init_db(conn: sqlite3.Connection) -> None:
    conn.executescript(SCHEMA.read_text(encoding="utf-8"))
    # Bản ghi cũ chưa có phiên bản prompt; NULL giữ nguyên ý nghĩa chưa ghi nhận.
    if "prompt_version" not in {row["name"] for row in conn.execute("PRAGMA table_info(llm_usage)")}:
        conn.execute("ALTER TABLE llm_usage ADD COLUMN prompt_version TEXT")
    # Trace cũ chưa ghi bước nào gọi model; NULL nghĩa là chưa ghi nhận.
    if "llm_json" not in {row["name"] for row in conn.execute("PRAGMA table_info(ai_trace_steps)")}:
        conn.execute("ALTER TABLE ai_trace_steps ADD COLUMN llm_json TEXT")


@contextmanager
def write_tx(conn: sqlite3.Connection):
    """BEGIN IMMEDIATE: kiểm tra rồi ghi trong cùng một transaction."""
    conn.execute("BEGIN IMMEDIATE")
    try:
        yield conn
    except BaseException:
        conn.execute("ROLLBACK")
        raise
    conn.execute("COMMIT")


def next_code(conn: sqlite3.Connection, prefix: str, width: int = 6) -> str:
    if not conn.in_transaction:
        raise RuntimeError("next_code phải chạy trong write_tx")
    conn.execute(
        "INSERT INTO ai_codes(prefix, last_value) VALUES (?, 1) "
        "ON CONFLICT(prefix) DO UPDATE SET last_value = last_value + 1",
        (prefix,),
    )
    value = conn.execute("SELECT last_value FROM ai_codes WHERE prefix = ?", (prefix,)).fetchone()[0]
    return f"{prefix}-{value:0{width}d}"
