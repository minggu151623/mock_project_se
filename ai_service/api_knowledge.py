"""HTTP API cho Section 2 (AI2): Trợ lý tri thức nghiệp vụ (OKA-01..04 & quản trị chỉ mục)."""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, Request
from pydantic import Field

from . import store
from .api_common import Body, ReasonText, get_conn, now_of, role_dependency, user_dep
from .auth import AIUser
from .knowledge import compare, context_assistant, indexer, qa, templates

router = APIRouter(prefix="/ai/knowledge")
admin_only = role_dependency("ADM")
index_readers = role_dependency("ADM", "MGR")


# ---------- OKA-01: Hỏi đáp theo vai trò có trích dẫn ----------


class QAIn(Body):
    question: str = Field(min_length=2, max_length=1500)
    top_k: int = Field(5, ge=1, le=10)
    doc_types: list[Literal["ORG", "POL", "SOP", "TPL", "FAQ", "WEB"]] | None = None


@router.post("/qa")
def knowledge_qa(body: QAIn, request: Request, user: AIUser = Depends(user_dep), conn=Depends(get_conn)):
    now = now_of(request)
    st = request.app.state
    st.limiter.guard(conn, user, qa.FEATURE, now)
    return qa.answer_question(
        conn,
        settings=st.settings,
        core=st.core,
        gateway=st.gateway,
        user=user,
        question=body.question,
        top_k=body.top_k,
        doc_types=body.doc_types,
        now=now,
    )


# ---------- OKA-02: Tìm biểu mẫu theo tình huống (chỉ ACTIVE) ----------


class TemplateIn(Body):
    situation: str = Field(min_length=2, max_length=1500)
    top_k: int = Field(5, ge=1, le=10)


@router.post("/templates")
def knowledge_templates(body: TemplateIn, request: Request, user: AIUser = Depends(user_dep), conn=Depends(get_conn)):
    now = now_of(request)
    st = request.app.state
    st.limiter.guard(conn, user, templates.FEATURE, now)
    return templates.find_templates(
        conn,
        settings=st.settings,
        core=st.core,
        gateway=st.gateway,
        user=user,
        situation=body.situation,
        top_k=body.top_k,
        now=now,
    )


# ---------- OKA-04: Trợ lý theo ngữ cảnh hồ sơ ----------


class ContextIn(Body):
    record_code: str = Field(min_length=4, max_length=40, pattern=r"^[A-Za-z]{3}-\d{4,12}$")
    record_type: Literal["REQUEST", "ORDER", "TRIP", "RENTAL", "LOT"] | None = None
    expected_version: int | None = Field(None, ge=1)
    question: str | None = Field(None, max_length=1000)


@router.post("/context")
def knowledge_context(body: ContextIn, request: Request, user: AIUser = Depends(user_dep), conn=Depends(get_conn)):
    now = now_of(request)
    st = request.app.state
    st.limiter.guard(conn, user, context_assistant.FEATURE, now)
    return context_assistant.assist_record_context(
        conn,
        settings=st.settings,
        core=st.core,
        gateway=st.gateway,
        user=user,
        record_code=body.record_code,
        record_type=body.record_type,
        expected_version=body.expected_version,
        question=body.question,
        now=now,
    )


# ---------- OKA-03: So sánh phiên bản tài liệu & danh mục được phép đọc ----------


class CompareIn(Body):
    doc_code: str = Field(min_length=3, max_length=60, pattern=r"^[A-Za-z0-9._-]+$")
    from_version: str = Field(min_length=1, max_length=30)
    to_version: str = Field(min_length=1, max_length=30)


@router.post("/compare")
def knowledge_compare(body: CompareIn, request: Request, user: AIUser = Depends(user_dep), conn=Depends(get_conn)):
    now = now_of(request)
    st = request.app.state
    st.limiter.guard(conn, user, compare.FEATURE, now)
    return compare.compare_document_versions(
        conn,
        settings=st.settings,
        core=st.core,
        gateway=st.gateway,
        user=user,
        doc_code=body.doc_code,
        from_version=body.from_version,
        to_version=body.to_version,
        now=now,
    )


@router.get("/documents")
def list_documents(
    request: Request,
    include_non_active: bool = True,
    user: AIUser = Depends(user_dep),
    conn=Depends(get_conn),
):
    now = now_of(request)
    st = request.app.state
    index_version, index_data = indexer.get_active_index(conn, st.settings, core=st.core, token=user.token, now=now)
    docs = indexer.list_authorized_documents(
        index_data,
        user_roles=user.roles,
        include_non_active=include_non_active,
    )
    # Nhóm theo mã tài liệu để UI OKA-03 chọn cặp phiên bản thuận tiện
    grouped: dict[str, dict] = {}
    for d in docs:
        entry = grouped.setdefault(
            d["code"],
            {
                "code": d["code"],
                "doc_type": d["doc_type"],
                "title": d["title"],
                "classification": d["classification"],
                "roles": d["roles"],
                "versions": [],
            },
        )
        entry["versions"].append({
            "version": d["version"],
            "status": d["status"],
            "effective_date": d["effective_date"],
            "supersedes": d["supersedes"],
            "chunk_count": d["chunk_count"],
        })
    items = sorted(grouped.values(), key=lambda x: x["code"])
    return {"index_version": index_version, "items": items}


# ---------- Quản trị chỉ mục tri thức (ADM / MGR) ----------


class IndexBuildIn(Body):
    version: str = Field(min_length=1, max_length=60, pattern=r"^[A-Za-z0-9._-]+$")
    include_website: bool = True


class IndexActivateIn(Body):
    version: str = Field(min_length=1, max_length=60, pattern=r"^[A-Za-z0-9._-]+$")
    reason: ReasonText


@router.get("/index")
def index_status(request: Request, user: AIUser = Depends(index_readers), conn=Depends(get_conn)):
    now = now_of(request)
    st = request.app.state
    active_version, data = indexer.get_active_index(conn, st.settings, core=st.core, token=user.token, now=now)
    versions = [v for v in store.list_versions(conn, indexer.INDEX_FEATURE) if v["kind"] == "INDEX"]
    return {
        "active_version": active_version,
        "document_count": len(data.get("documents") or []),
        "chunk_count": len(data.get("chunks") or []),
        "corpus_sha256": data.get("corpus_sha256"),
        "versions": versions,
    }


@router.post("/index/build", status_code=201)
def build_index(body: IndexBuildIn, request: Request, user: AIUser = Depends(admin_only), conn=Depends(get_conn)):
    now = now_of(request)
    st = request.app.state
    return indexer.stage_index(
        conn,
        st.settings,
        version=body.version,
        actor=user.username,
        now=now,
        core=st.core,
        token=user.token,
        include_website=body.include_website,
    )


@router.post("/index/activate")
def activate_index(body: IndexActivateIn, request: Request, user: AIUser = Depends(admin_only), conn=Depends(get_conn)):
    from ai_eval.knowledge.eval_knowledge import evaluate_index_data

    now = now_of(request)
    st = request.app.state
    return indexer.activate_index_with_eval(
        conn,
        st.settings,
        version=body.version,
        reason=body.reason,
        actor=user.username,
        now=now,
        evaluator=evaluate_index_data,
    )
