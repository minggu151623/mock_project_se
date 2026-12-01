"""OKA-03: So sánh hai phiên bản tài liệu nghiệp vụ và phân tích ảnh hưởng.

- Kiểm tra quyền đọc của người dùng trên CẢ hai phiên bản trước khi so sánh (không lộ tài liệu trái quyền).
- Tính diff cấu trúc theo từng mục heading bằng code Python và trả cặp văn bản `before_text`/`after_text`
  để hiển thị trực tiếp với component `DiffView` của `ai_web`.
"""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from .. import store
from ..auth import AIUser
from ..config import Settings
from ..core_client import CoreClient
from ..errors import Forbidden, NotFound, ValidationFailed
from ..llm import LLMGateway, ProviderCall
from .indexer import get_active_index
from .retriever import can_access_chunk
from .security import chunk_to_citation, strip_injection_lines

FEATURE = "ai2_doc_compare"
PROMPT_VERSION = "v1"

SYSTEM_EXTRA = """Bạn là Trợ lý phân tích thay đổi tài liệu nghiệp vụ (OKA-03).
Dựa trên bảng khác biệt giữa hai phiên bản trong <du_lieu>, hãy tóm tắt rõ những điểm thêm/bớt/sửa quan trọng,
các vai trò bị ảnh hưởng và khuyến nghị áp dụng. Không bịa nội dung không xuất hiện trong bản diff."""


class CompareLLMOut(BaseModel):
    model_config = ConfigDict(extra="forbid")
    impact_summary: str = Field(min_length=1, max_length=2000)
    impacted_roles: list[str] = Field(default_factory=list, max_length=8)
    action_items: list[str] = Field(default_factory=list, max_length=8)


def fake_handler(call: ProviderCall) -> dict[str, Any]:
    diff_data = json.loads(call.untrusted.get("diff_summary") or "{}")
    added = diff_data.get("added_sections") or []
    removed = diff_data.get("removed_sections") or []
    modified = diff_data.get("modified_sections") or []
    roles = diff_data.get("impacted_roles") or []
    parts = []
    if added:
        parts.append(f"thêm {len(added)} mục mới ({', '.join(s['section_id'] for s in added)})")
    if modified:
        parts.append(f"sửa đổi {len(modified)} mục ({', '.join(s['section_id'] for s in modified)})")
    if removed:
        parts.append(f"loại bỏ {len(removed)} mục ({', '.join(s['section_id'] for s in removed)})")
    change_desc = "; ".join(parts) if parts else "chỉ cập nhật metadata, không thay đổi nội dung mục"
    summary = (
        f"So sánh {diff_data.get('doc_code')} từ bản {diff_data.get('from_version')} sang "
        f"bản {diff_data.get('to_version')}: {change_desc}."
    )
    actions = [
        f"Phổ biến phiên bản {diff_data.get('to_version')} cho các vai trò: {', '.join(roles) or 'Tất cả'}.",
        "Đảm bảo quy trình vận hành và biểu mẫu liên quan chỉ dùng phiên bản đang có hiệu lực (ACTIVE).",
    ]
    if added:
        actions.append(f"Rà soát các bước mới bổ sung ở mục {', '.join(s['section_id'] for s in added)}.")
    return {
        "impact_summary": summary,
        "impacted_roles": roles,
        "action_items": actions,
    }


def _reconstruct_sections(chunks: list[dict[str, Any]]) -> dict[str, dict[str, str]]:
    sections: dict[str, dict[str, str]] = {}
    for ch in chunks:
        sid = str(ch["section_id"])
        body_lines = ch["text"].splitlines()
        if body_lines and body_lines[0].startswith("[") and body_lines[0].endswith("]"):
            body_lines = body_lines[1:]
        body = "\n".join(body_lines).strip()
        if sid in sections:
            sections[sid]["text"] += "\n\n" + body
        else:
            sections[sid] = {"section_id": sid, "section_title": ch["section_title"], "text": body}
    return sections


def _render_doc_text(sections: dict[str, dict[str, str]]) -> str:
    blocks = []
    for sid in sorted(sections.keys(), key=lambda s: [int(p) if p.isdigit() else p for p in s.split(".")]):
        sec = sections[sid]
        blocks.append(f"Mục {sid}. {sec['section_title']}\n{sec['text']}")
    return "\n\n".join(blocks)


def compare_document_versions(
    conn: sqlite3.Connection,
    *,
    settings: Settings,
    core: CoreClient | None,
    gateway: LLMGateway,
    user: AIUser,
    doc_code: str,
    from_version: str,
    to_version: str,
    now: datetime,
) -> dict[str, Any]:
    """Thực thi OKA-03: so sánh hai phiên bản của cùng một tài liệu trong phạm vi quyền người dùng."""
    code = (doc_code or "").strip().upper()
    v_from = (from_version or "").strip()
    v_to = (to_version or "").strip()
    if v_from == v_to:
        raise ValidationFailed("Cần chọn hai phiên bản khác nhau để so sánh.", details={"field": "to_version"})

    index_version, index_data = get_active_index(conn, settings, core=core, token=user.token, now=now)
    docs = index_data.get("documents") or []
    doc_from = next((d for d in docs if d["code"] == code and str(d["version"]) == v_from), None)
    doc_to = next((d for d in docs if d["code"] == code and str(d["version"]) == v_to), None)
    if doc_from is None or doc_to is None:
        raise NotFound(
            f"Không tìm thấy đủ hai phiên bản {v_from} và {v_to} cho tài liệu {code}.",
            details={"doc_code": code, "from_version": v_from, "to_version": v_to},
        )

    # Kiểm soát RBAC trên cả hai phiên bản trước khi tính diff
    if not (can_access_chunk(doc_from, user.roles) and can_access_chunk(doc_to, user.roles)):
        raise Forbidden("Bạn không có quyền đọc hoặc so sánh phiên bản của tài liệu này.")

    all_chunks = index_data.get("chunks") or []
    chunks_from = [c for c in all_chunks if c["doc_code"] == code and str(c["version"]) == v_from]
    chunks_to = [c for c in all_chunks if c["doc_code"] == code and str(c["version"]) == v_to]

    sec_from = _reconstruct_sections(chunks_from)
    sec_to = _reconstruct_sections(chunks_to)

    added_sections = [
        {"section_id": sid, "section_title": sec_to[sid]["section_title"]}
        for sid in sorted(set(sec_to) - set(sec_from))
    ]
    removed_sections = [
        {"section_id": sid, "section_title": sec_from[sid]["section_title"]}
        for sid in sorted(set(sec_from) - set(sec_to))
    ]
    modified_sections = [
        {
            "section_id": sid,
            "old_title": sec_from[sid]["section_title"],
            "new_title": sec_to[sid]["section_title"],
        }
        for sid in sorted(set(sec_from) & set(sec_to))
        if sec_from[sid]["text"] != sec_to[sid]["text"] or sec_from[sid]["section_title"] != sec_to[sid]["section_title"]
    ]

    metadata_changes: dict[str, dict[str, Any]] = {}
    for field in ("title", "status", "effective_date", "classification", "roles", "srs_refs"):
        if doc_from.get(field) != doc_to.get(field):
            metadata_changes[field] = {"from": doc_from.get(field), "to": doc_to.get(field)}

    impacted_roles = sorted(set(doc_from.get("roles") or ()) | set(doc_to.get("roles") or ()))
    if not impacted_roles and (doc_from.get("classification") == "PUBLIC" or doc_to.get("classification") == "PUBLIC"):
        impacted_roles = ["PUBLIC"]

    before_text = _render_doc_text(sec_from)
    after_text = _render_doc_text(sec_to)

    diff_payload = {
        "doc_code": code,
        "from_version": v_from,
        "to_version": v_to,
        "added_sections": added_sections,
        "removed_sections": removed_sections,
        "modified_sections": modified_sections,
        "metadata_changes": metadata_changes,
        "impacted_roles": impacted_roles,
    }
    llm = gateway.generate(
        conn,
        user=user,
        feature=FEATURE,
        prompt_version=PROMPT_VERSION,
        task="Phân tích ngắn gọn tác động của các thay đổi giữa hai phiên bản tài liệu đối với các vai trò liên quan.",
        untrusted={
            "diff_summary": json.dumps(diff_payload, ensure_ascii=False),
            "before_text": before_text[:4000],
            "after_text": after_text[:4000],
        },
        output_model=CompareLLMOut,
        now=now,
        system_extra=SYSTEM_EXTRA,
    )
    out: CompareLLMOut = llm.output  # type: ignore[assignment]

    citations = []
    if chunks_from:
        citations.append(chunk_to_citation(chunks_from[0]))
    if chunks_to:
        citations.append(chunk_to_citation(chunks_to[0]))

    output = {
        "doc_code": code,
        "from_version": v_from,
        "to_version": v_to,
        "from_status": doc_from["status"],
        "to_status": doc_to["status"],
        "impact_summary": strip_injection_lines(out.impact_summary),
        "impacted_roles": impacted_roles,
        "action_items": [a for a in (strip_injection_lines(x) for x in out.action_items) if a],
        "added_sections": added_sections,
        "removed_sections": removed_sections,
        "modified_sections": modified_sections,
        "metadata_changes": metadata_changes,
        "citations": citations,
    }
    versions = {**llm.versions, "index": index_version}
    result = store.record_result(
        conn,
        feature=FEATURE,
        subject_ref=f"{code}:{v_from}->{v_to}",
        subject_version=None,
        username=user.username,
        versions=versions,
        input_ref={"doc_code": code, "from_version": v_from, "to_version": v_to},
        output=output,
        now=now,
    )
    return {
        "result": result,
        "before_text": before_text,
        "after_text": after_text,
        "before_title": f"{code} v{v_from} ({doc_from['status']})",
        "after_title": f"{code} v{v_to} ({doc_to['status']})",
        "citations": citations,
        "index_version": index_version,
    }
