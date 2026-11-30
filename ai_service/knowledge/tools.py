"""Agent Tool `tra_cuu_quy_dinh` do Section 2 cung cấp cho Section 5 (WAA-02 và các Agent khác).

Cách sử dụng từ Section 5:
    from ai_service.knowledge.tools import TRA_CUU_QUY_DINH_TOOL
    runner = AgentRunner(feature, [..., TRA_CUU_QUY_DINH_TOOL], max_steps=6)

Hợp đồng:
- effect = "READ" (chỉ đọc, tuyệt đối không ghi vào core hay tạo pending_action).
- Tự động đọc `ctx.user.roles` để lọc quyền tài liệu trước khi truy xuất.
- Chỉ trả đoạn trích từ tài liệu ACTIVE và trả `sources` đúng định dạng trace của AgentRunner.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from ..agent.runtime import Tool, ToolContext
from ..auth import ALL_ROLES
from .indexer import get_active_index
from .retriever import retrieve
from .security import chunk_to_citation, is_prompt_injection


class TraCuuQuyDinhIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    query: str = Field(min_length=2, max_length=500)
    doc_types: list[Literal["ORG", "POL", "SOP", "TPL", "FAQ", "WEB"]] | None = None
    top_k: int = Field(5, ge=1, le=10)


def tra_cuu_quy_dinh(ctx: ToolContext, args: TraCuuQuyDinhIn) -> dict:
    """Truy cứu quy định/SOP/biểu mẫu ACTIVE theo đúng vai trò người đang kích hoạt Agent."""
    index_version, index_data = get_active_index(
        ctx.conn, ctx.settings, core=ctx.core, token=ctx.user.token, now=ctx.now
    )
    if is_prompt_injection(args.query):
        return {
            "index_version": index_version,
            "sufficient_evidence": False,
            "injection_blocked": True,
            "items": [],
            "citations": [],
            "sources": [],
        }

    chunks = retrieve(
        index_data,
        args.query,
        user_roles=ctx.user.roles,
        top_k=args.top_k,
        doc_types=args.doc_types,
        allowed_statuses=frozenset({"ACTIVE"}),
    )
    citations = [chunk_to_citation(c) for c in chunks]
    sources = [f"{c['doc_code']}@v{c['version']}#{c['section_id']}" for c in chunks]
    items = [
        {
            "doc_code": c["doc_code"],
            "title": c["title"],
            "version": c["version"],
            "status": c["status"],
            "section_id": c["section_id"],
            "section_title": c["section_title"],
            "excerpt": cit["excerpt"],
            "score": c["score"],
        }
        for c, cit in zip(chunks, citations)
    ]
    return {
        "index_version": index_version,
        "sufficient_evidence": bool(items),
        "injection_blocked": False,
        "items": items,
        "citations": citations,
        "sources": sources,
    }


def make_tra_cuu_quy_dinh_tool() -> Tool:
    return Tool(
        name="tra_cuu_quy_dinh",
        description=(
            "Tra cứu chính sách (POL), quy trình (SOP), biểu mẫu hiệu lực (TPL) và FAQ nghiệp vụ "
            "theo đúng vai trò người dùng; trả đoạn trích kèm nguồn trích dẫn chuẩn."
        ),
        input_model=TraCuuQuyDinhIn,
        roles=ALL_ROLES,
        effect="READ",
        func=tra_cuu_quy_dinh,
        timeout_s=10.0,
        retryable=True,
    )


TRA_CUU_QUY_DINH_TOOL = make_tra_cuu_quy_dinh_tool()
