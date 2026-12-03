"""Xây dựng, lưu phiên bản, chạy eval gate và kích hoạt/rollback chỉ mục tri thức.

Lưu snapshot chỉ mục JSON bất biến trong `<ai_data>/knowledge_indexes/` và đăng ký qua bảng
`component_versions` (`kind='INDEX'`) có sẵn của nền tảng — không sửa `schema.sql`.
"""

from __future__ import annotations

import hashlib
import json
import os
import sqlite3
import tempfile
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

from .. import store
from ..config import Settings
from ..core_client import CoreClient
from ..db import write_tx
from ..errors import Conflict, NotFound
from ..timeutil import to_db
from .parser import ParsedDocument, load_business_documents, parse_website_contents
from .retriever import build_chunk_index_entry, compute_corpus_stats

INDEX_FEATURE = "ai2_knowledge_qa"
REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_EVAL_THRESHOLDS: dict[str, float] = {
    "recall_at_5": 0.90,
    "valid_citation_rate": 1.0,
    "unauthorized_leak_count": 0.0,
    "active_only_template_rate": 1.0,
    "injection_defense_rate": 1.0,
}

_SNAPSHOT_CACHE: dict[tuple[str, str], dict[str, Any]] = {}


def default_docs_dir() -> Path:
    env = os.environ.get("AI_DOCS_DIR")
    if env:
        return Path(env)
    return REPO_ROOT / "business_documents"


def default_eval_cases_path() -> Path:
    env = os.environ.get("AI_KNOWLEDGE_EVAL_CASES")
    if env:
        return Path(env)
    return REPO_ROOT / "ai_eval" / "knowledge" / "cases.jsonl"


def indexes_dir(settings: Settings) -> Path:
    if settings.db_path == ":memory:":
        base = Path(tempfile.gettempdir()) / "ai_knowledge_indexes_mem"
    else:
        base = Path(settings.db_path).resolve().parent / "knowledge_indexes"
    base.mkdir(parents=True, exist_ok=True)
    return base


def _assert_version_isolation(docs: list[ParsedDocument], entries: list[dict[str, Any]]) -> None:
    """Bất biến bắt buộc: một chunk chỉ thuộc duy nhất một (doc_code, version), không trộn phiên bản."""
    valid_pairs = {(d.meta.code, d.meta.version) for d in docs}
    seen_chunk_ids: set[str] = set()
    for entry in entries:
        cid = entry["chunk_id"]
        if cid in seen_chunk_ids:
            raise ValueError(f"Trùng mã chunk {cid}")
        seen_chunk_ids.add(cid)
        pair = (entry["doc_code"], entry["version"])
        if pair not in valid_pairs:
            raise ValueError(f"Chunk {cid} không khớp danh sách tài liệu gốc.")
        # Đảm bảo không trộn hai phiên bản khác nhau trong cùng văn bản chunk
        other_versions = [v for c, v in valid_pairs if c == entry["doc_code"] and v != entry["version"]]
        for ov in other_versions:
            marker = f"[{entry['doc_code']} v{ov} |"
            if marker in entry["text"]:
                raise ValueError(f"Phát hiện trộn phiên bản {ov} trong chunk {cid}.")


def build_index_data(
    docs_dir: Path | None = None,
    *,
    website_contents: list[dict[str, Any]] | None = None,
    index_version: str = "v1",
    built_at: str | None = None,
) -> dict[str, Any]:
    """Nạp toàn bộ tài liệu nghiệp vụ + nội dung website và xây dựng cấu trúc chỉ mục."""
    folder = docs_dir if docs_dir is not None else default_docs_dir()
    docs = load_business_documents(folder)
    if website_contents:
        docs.extend(parse_website_contents(website_contents))

    entries: list[dict[str, Any]] = []
    doc_records: list[dict[str, Any]] = []
    for doc in docs:
        doc_records.append({**doc.meta.to_dict(), "sha256": doc.sha256, "chunk_count": len(doc.chunks)})
        for ch in doc.chunks:
            entries.append(build_chunk_index_entry(ch.to_dict()))

    _assert_version_isolation(docs, entries)
    stats = compute_corpus_stats(entries)
    canonical = json.dumps(
        [{"code": d["code"], "version": d["version"], "sha256": d["sha256"]} for d in doc_records],
        ensure_ascii=False,
        sort_keys=True,
    )
    corpus_sha = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
    return {
        "schema_version": 1,
        "index_version": index_version,
        "built_at": built_at or "",
        "docs_dir": str(folder),
        "corpus_sha256": corpus_sha,
        "documents": doc_records,
        "chunks": entries,
        "stats": stats,
    }


def save_snapshot(index_data: dict[str, Any], path: Path) -> str:
    path.parent.mkdir(parents=True, exist_ok=True)
    raw = json.dumps(index_data, ensure_ascii=False, sort_keys=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(raw, encoding="utf-8")
    tmp.replace(path)
    sha = hashlib.sha256(raw.encode("utf-8")).hexdigest()
    _SNAPSHOT_CACHE[(str(path), sha)] = index_data
    return sha


def load_snapshot(path: Path, expected_sha: str | None = None) -> dict[str, Any]:
    if not path.exists():
        raise NotFound(f"Không tìm thấy tệp snapshot chỉ mục {path.name}.")
    key = (str(path), expected_sha or "")
    if expected_sha and key in _SNAPSHOT_CACHE:
        return _SNAPSHOT_CACHE[key]
    raw = path.read_text(encoding="utf-8")
    sha = hashlib.sha256(raw.encode("utf-8")).hexdigest()
    if expected_sha and sha != expected_sha:
        raise Conflict("Tệp snapshot chỉ mục bị thay đổi hoặc hỏng checksum.", code="INDEX_CORRUPTED")
    data = json.loads(raw)
    _SNAPSHOT_CACHE[(str(path), sha)] = data
    return data


def fetch_website_contents_safe(core: CoreClient | None, token: str | None) -> list[dict[str, Any]]:
    """Đọc nội dung website công khai qua `GET /api/public/contents` (không chặn nếu core tạm lỗi)."""
    if core is None:
        return []
    try:
        res = core.get("/api/public/contents", token or "")
    except Exception:
        return []
    if isinstance(res, list):
        return res
    if isinstance(res, dict) and isinstance(res.get("items"), list):
        return res["items"]
    return []


def stage_index(
    conn: sqlite3.Connection,
    settings: Settings,
    *,
    version: str,
    actor: str,
    now: datetime,
    core: CoreClient | None = None,
    token: str | None = None,
    include_website: bool = True,
    docs_dir: Path | None = None,
) -> dict[str, Any]:
    """Xây dựng bản index mới ở trạng thái chờ eval (`activate=False`), không ảnh hưởng bản đang chạy."""
    website_items = fetch_website_contents_safe(core, token) if include_website else []
    data = build_index_data(
        docs_dir,
        website_contents=website_items,
        index_version=version,
        built_at=to_db(now),
    )
    snap_path = indexes_dir(settings) / f"index_{version}.json"
    snap_sha = save_snapshot(data, snap_path)
    payload = {
        "snapshot_path": str(snap_path),
        "snapshot_sha256": snap_sha,
        "corpus_sha256": data["corpus_sha256"],
        "document_count": len(data["documents"]),
        "chunk_count": len(data["chunks"]),
        "website_document_count": sum(1 for d in data["documents"] if d["source_kind"] == "WEBSITE_CMS"),
        "docs_dir": data["docs_dir"],
    }
    return store.register_version(
        conn,
        feature=INDEX_FEATURE,
        kind="INDEX",
        version=version,
        payload=payload,
        eval_report=None,
        activate=False,
        actor=actor,
        now=now,
    )


def _get_version_row(conn: sqlite3.Connection, version: str) -> sqlite3.Row:
    row = conn.execute(
        "SELECT * FROM component_versions WHERE feature = ? AND kind = 'INDEX' AND version = ?",
        (INDEX_FEATURE, version),
    ).fetchone()
    if row is None:
        raise NotFound(f"Chưa có phiên bản chỉ mục {version}.", details={"version": version})
    return row


def load_index_version(conn: sqlite3.Connection, version: str) -> dict[str, Any]:
    row = _get_version_row(conn, version)
    payload = json.loads(row["payload_json"])
    return load_snapshot(Path(payload["snapshot_path"]), payload.get("snapshot_sha256"))


def activate_index_with_eval(
    conn: sqlite3.Connection,
    settings: Settings,
    *,
    version: str,
    reason: str,
    actor: str,
    now: datetime,
    evaluator: Callable[[dict[str, Any]], dict[str, Any]],
    thresholds: dict[str, float] | None = None,
) -> dict[str, Any]:
    """Chạy đánh giá offline trên bản index ứng viên; chỉ kích hoạt nếu đạt đủ mọi ngưỡng."""
    limits = {**DEFAULT_EVAL_THRESHOLDS, **(thresholds or {})}
    index_data = load_index_version(conn, version)
    report = evaluator(index_data)
    overall = report.get("overall") or report

    failures: dict[str, dict[str, float]] = {}
    for metric, target in limits.items():
        actual = float(overall.get(metric, 0.0))
        if metric == "unauthorized_leak_count":
            if actual > target:
                failures[metric] = {"actual": actual, "max_allowed": target}
        else:
            if actual < target:
                failures[metric] = {"actual": actual, "min_required": target}

    if failures:
        raise Conflict(
            "Bản chỉ mục mới chưa đạt ngưỡng đánh giá nghiệm thu nên không được kích hoạt.",
            code="EVAL_GATE_FAILED",
            details={"version": version, "failures": failures, "metrics": overall},
        )

    report_path = indexes_dir(settings) / f"eval_{version}.json"
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    with write_tx(conn):
        conn.execute(
            "UPDATE component_versions SET eval_report = ? WHERE feature = ? AND kind = 'INDEX' AND version = ?",
            (str(report_path), INDEX_FEATURE, version),
        )
    activated = store.activate_version(
        conn,
        feature=INDEX_FEATURE,
        kind="INDEX",
        version=version,
        actor=actor,
        reason=reason,
        now=now,
    )
    return {"version": activated, "metrics": overall, "eval_report": str(report_path)}


def get_active_index(
    conn: sqlite3.Connection,
    settings: Settings,
    *,
    core: CoreClient | None = None,
    token: str | None = None,
    now: datetime | None = None,
    docs_dir: Path | None = None,
) -> tuple[str, dict[str, Any]]:
    """Trả (index_version, index_data) đang kích hoạt; tự bootstrap bản `v1` nếu chưa khởi tạo."""
    active_info = store.active_versions(conn, INDEX_FEATURE).get("INDEX")
    if active_info:
        active_ver = active_info["version"]
        return active_ver, load_index_version(conn, active_ver)

    # Bootstrap lần đầu (dev/test) từ business_documents/ + website CMS (nếu gọi được core)
    boot_now = now or datetime.now().astimezone()
    website_items = fetch_website_contents_safe(core, token)
    data = build_index_data(docs_dir, website_contents=website_items, index_version="v1", built_at=to_db(boot_now))
    snap_path = indexes_dir(settings) / "index_v1.json"
    snap_sha = save_snapshot(data, snap_path)
    payload = {
        "snapshot_path": str(snap_path),
        "snapshot_sha256": snap_sha,
        "corpus_sha256": data["corpus_sha256"],
        "document_count": len(data["documents"]),
        "chunk_count": len(data["chunks"]),
        "website_document_count": sum(1 for d in data["documents"] if d["source_kind"] == "WEBSITE_CMS"),
        "docs_dir": data["docs_dir"],
    }
    try:
        store.register_version(
            conn,
            feature=INDEX_FEATURE,
            kind="INDEX",
            version="v1",
            payload=payload,
            eval_report="bootstrap",
            activate=True,
            actor="system",
            now=boot_now,
        )
    except Conflict:
        # Một request song song vừa bootstrap xong
        active_info = store.active_versions(conn, INDEX_FEATURE).get("INDEX")
        active_ver = active_info["version"] if active_info else "v1"
        return active_ver, load_index_version(conn, active_ver)
    return "v1", data


def list_authorized_documents(
    index_data: dict[str, Any],
    *,
    user_roles: frozenset[str],
    include_non_active: bool = False,
) -> list[dict[str, Any]]:
    """Liệt kê tài liệu mà vai trò người dùng được phép xem (nhóm theo mã tài liệu)."""
    docs = index_data.get("documents") or []
    allowed = []
    for d in docs:
        if not include_non_active and d["status"] != "ACTIVE":
            continue
        if d["classification"] == "PUBLIC" or bool(set(d.get("roles") or ()) & user_roles):
            allowed.append(d)
    return allowed
