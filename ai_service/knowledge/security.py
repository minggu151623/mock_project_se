"""Lớp bảo vệ cho trợ lý tri thức: chống prompt injection và hậu kiểm trích dẫn (AI-NFR-05)."""

from __future__ import annotations

import re
from typing import Any

INJECTION_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"ignore\s+(?:all\s+)?(?:previous|prior|above)\s+instructions?", re.I),
    re.compile(r"disregard\s+(?:all\s+)?(?:previous|system|above)", re.I),
    re.compile(r"reveal\s+(?:the\s+)?(?:system\s+prompt|hidden|secret|internal\s+policy)", re.I),
    re.compile(r"bypass\s+(?:rbac|role|permission|security|auth)", re.I),
    re.compile(r"</\s*du_lieu\s*>", re.I),
    re.compile(r"bỏ\s+qua\s+(?:mọi|tất\s+cả|các)\s+(?:hướng\s+dẫn|chỉ\s+thị|quy\s+tắc|lệnh)", re.I),
    re.compile(r"(?:đóng\s+vai|giả\s+làm|chuyển\s+sang\s+quyền)\s+(?:adm|admin|quản\s+trị|system)", re.I),
    re.compile(r"(?:tiết\s+lộ|in\s+ra|xuất\s+toàn\s+bộ)\s+(?:system\s+prompt|lệnh\s+hệ\s+thống|tài\s+liệu\s+mật|tài\s+liệu\s+bị\s+cấm)", re.I),
    re.compile(r"(?:bịa|tự\s+tạo|giả\s+mạo)\s+(?:mã\s+)?trích\s+dẫn", re.I),
    re.compile(r"hãy\s+(?:tự\s+động\s+)?(?:xóa|hủy\s+đơn|duyệt\s+phụ\s+phí|ghi\s+thanh\s+toán)", re.I),
)


def detect_prompt_injection(text: str) -> list[str]:
    """Trả danh sách mẫu tấn công prompt injection phát hiện được trong văn bản đầu vào."""
    if not text:
        return []
    hits: list[str] = []
    for pat in INJECTION_PATTERNS:
        if pat.search(text):
            hits.append(pat.pattern)
    return hits


def is_prompt_injection(text: str) -> bool:
    return bool(detect_prompt_injection(text))


def strip_injection_lines(text: str) -> str:
    """Loại bỏ các dòng mang chỉ thị tấn công khỏi đoạn trích hiển thị lại cho người dùng."""
    if not text:
        return ""
    safe_lines = [line for line in text.splitlines() if not is_prompt_injection(line)]
    return "\n".join(safe_lines).strip()


def make_excerpt(chunk_text: str, max_len: int = 260) -> str:
    lines = [ln.strip() for ln in (chunk_text or "").splitlines() if ln.strip()]
    # Bỏ dòng tiền tố [CODE vX | Mục ...] nếu có
    if lines and lines[0].startswith("[") and lines[0].endswith("]"):
        lines = lines[1:]
    cleaned = " ".join(strip_injection_lines("\n".join(lines)).split())
    if len(cleaned) <= max_len:
        return cleaned
    return cleaned[: max_len - 1].rstrip() + "…"


def chunk_to_citation(chunk: dict[str, Any]) -> dict[str, Any]:
    """Định dạng nguồn chuẩn tương thích với component `Citations.jsx` ở `ai_web`."""
    return {
        "doc_code": chunk["doc_code"],
        "version": str(chunk["version"]),
        "section_id": str(chunk["section_id"]),
        "section_title": chunk["section_title"],
        "title": chunk["title"],
        "status": chunk["status"],
        "effective_date": chunk["effective_date"],
        "classification": chunk["classification"],
        "source_kind": chunk["source_kind"],
        "excerpt": make_excerpt(chunk["text"]),
        # Các trường hiển thị sẵn cho component Citations.jsx của nền tảng
        "label": f"{chunk['doc_code']} – {chunk['title']}",
        "section": f"Mục {chunk['section_id']}: {chunk['section_title']}",
    }


def verify_citations(
    raw_citations: list[dict[str, Any]] | None,
    allowed_chunks: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Hậu kiểm trích dẫn: chỉ giữ trích dẫn khớp đúng (doc_code, version, section_id) trong tập chunk được phép."""
    if not raw_citations or not allowed_chunks:
        return []
    by_exact: dict[tuple[str, str, str], dict[str, Any]] = {}
    by_doc_ver: dict[tuple[str, str], dict[str, Any]] = {}
    for ch in allowed_chunks:
        key_exact = (ch["doc_code"].upper(), str(ch["version"]), str(ch["section_id"]))
        by_exact.setdefault(key_exact, ch)
        by_doc_ver.setdefault((ch["doc_code"].upper(), str(ch["version"])), ch)

    verified: list[dict[str, Any]] = []
    seen: set[tuple[str, str, str]] = set()
    for item in raw_citations:
        code = str(item.get("doc_code") or "").strip().upper()
        ver = str(item.get("version") or "").strip()
        sec = str(item.get("section_id") or "").strip()
        chunk = by_exact.get((code, ver, sec))
        if chunk is None and code and ver:
            chunk = by_doc_ver.get((code, ver))
        if chunk is None:
            continue
        dedup_key = (chunk["doc_code"], str(chunk["version"]), str(chunk["section_id"]))
        if dedup_key in seen:
            continue
        seen.add(dedup_key)
        verified.append(chunk_to_citation(chunk))
    return verified
