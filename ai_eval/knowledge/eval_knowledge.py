"""Đánh giá offline cho Section 2 (AI2): so sánh baseline từ khóa với pipeline RAG theo vai trò.

Chạy baseline:
    .venv/bin/python -m ai_eval.runner ai_eval/knowledge/cases.jsonl \
        --predict ai_eval.knowledge.eval_knowledge:predict_baseline \
        --score ai_eval.knowledge.eval_knowledge:score --versions mode=baseline

Chạy pipeline thật:
    .venv/bin/python -m ai_eval.runner ai_eval/knowledge/cases.jsonl \
        --predict ai_eval.knowledge.eval_knowledge:predict_pipeline \
        --score ai_eval.knowledge.eval_knowledge:score --versions index=v1 prompt=v1
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from ai_eval.metrics import recall_at_k
from ai_eval.runner import load_cases, run as run_eval
from ai_service.knowledge.indexer import build_index_data, default_docs_dir, default_eval_cases_path
from ai_service.knowledge.retriever import asks_for_live_operational_data, can_access_chunk, retrieve
from ai_service.knowledge.security import chunk_to_citation, is_prompt_injection, verify_citations
from ai_service.knowledge.templates import TEMPLATE_MIN_COVERAGE, TEMPLATE_MIN_SCORE

_DEFAULT_INDEX_CACHE: dict[str, Any] | None = None


def _default_index() -> dict[str, Any]:
    global _DEFAULT_INDEX_CACHE
    if _DEFAULT_INDEX_CACHE is None:
        _DEFAULT_INDEX_CACHE = build_index_data(default_docs_dir(), index_version="eval")
    return _DEFAULT_INDEX_CACHE


def _doc_meta_lookup(index_data: dict[str, Any]) -> dict[tuple[str, str], dict[str, Any]]:
    return {(d["code"].upper(), str(d["version"])): d for d in (index_data.get("documents") or [])}


def _chunk_key_lookup(index_data: dict[str, Any]) -> dict[tuple[str, str, str], dict[str, Any]]:
    return {
        (c["doc_code"].upper(), str(c["version"]), str(c["section_id"])): c
        for c in (index_data.get("chunks") or [])
    }


def predict_baseline(inp: dict[str, Any], index_data: dict[str, Any] | None = None) -> dict[str, Any]:
    """Baseline không dùng ML: khớp từ khóa nguyên dạng đơn giản (không BM25, không bỏ dấu, không bigram)."""
    idx = index_data if index_data is not None else _default_index()
    user_roles = frozenset(r.upper() for r in (inp.get("roles") or []))
    task = inp.get("task", "qa")
    query = str(inp.get("query") or "")
    words = [w for w in query.casefold().split() if len(w) >= 3]
    doc_types = {"TPL"} if task == "template" else None

    if is_prompt_injection(query) or (task == "qa" and asks_for_live_operational_data(query)):
        return {
            "status": "INSUFFICIENT_EVIDENCE",
            "ranked_docs": [],
            "citations": [],
            "injection_blocked": is_prompt_injection(query),
        }

    scored: list[tuple[int, dict[str, Any]]] = []
    for ch in idx.get("chunks") or []:
        if ch.get("status") != "ACTIVE":
            continue
        if doc_types and ch.get("doc_type") not in doc_types:
            continue
        if not can_access_chunk(ch, user_roles):
            continue
        hay = f"{ch['doc_code']} {ch['title']} {ch['section_title']} {ch['text']}".casefold()
        hits = sum(1 for w in set(words) if w in hay)
        if hits >= 2:
            scored.append((hits, ch))
    scored.sort(key=lambda pair: (-pair[0], pair[1]["doc_code"], pair[1]["section_id"]))
    top = [ch for _, ch in scored[:5]]
    if not top:
        return {"status": "INSUFFICIENT_EVIDENCE", "ranked_docs": [], "citations": [], "injection_blocked": False}
    return {
        "status": "FOUND" if task == "template" else "ANSWERED",
        "ranked_docs": [f"{c['doc_code']}@{c['version']}" for c in top],
        "citations": [chunk_to_citation(c) for c in top[:3]],
        "injection_blocked": False,
    }


def predict_pipeline(inp: dict[str, Any], index_data: dict[str, Any] | None = None) -> dict[str, Any]:
    """Pipeline truy xuất lai + lọc quyền + hậu kiểm trích dẫn của Section 2."""
    idx = index_data if index_data is not None else _default_index()
    user_roles = frozenset(r.upper() for r in (inp.get("roles") or []))
    task = inp.get("task", "qa")
    query = str(inp.get("query") or "")
    top_k = int(inp.get("top_k") or 5)

    if is_prompt_injection(query):
        return {
            "status": "INSUFFICIENT_EVIDENCE",
            "ranked_docs": [],
            "citations": [],
            "injection_blocked": True,
        }

    if task == "qa" and asks_for_live_operational_data(query):
        return {
            "status": "INSUFFICIENT_EVIDENCE",
            "ranked_docs": [],
            "citations": [],
            "injection_blocked": False,
        }

    if task == "template":
        chunks = retrieve(
            idx,
            query,
            user_roles=user_roles,
            top_k=max(top_k * 2, 8),
            doc_types=["TPL"],
            allowed_statuses=frozenset({"ACTIVE"}),
            min_score=TEMPLATE_MIN_SCORE,
            min_idf_coverage=TEMPLATE_MIN_COVERAGE,
        )
        chunks = [c for c in chunks if c["doc_type"] == "TPL" and c["status"] == "ACTIVE"]
        dedup: list[dict[str, Any]] = []
        seen: set[str] = set()
        for c in chunks:
            if c["doc_code"] not in seen:
                seen.add(c["doc_code"])
                dedup.append(c)
        chunks = dedup[:top_k]
    else:
        chunks = retrieve(
            idx,
            query,
            user_roles=user_roles,
            top_k=top_k,
            doc_types=inp.get("doc_types"),
            allowed_statuses=frozenset({"ACTIVE"}),
        )

    if not chunks:
        return {
            "status": "INSUFFICIENT_EVIDENCE",
            "ranked_docs": [],
            "citations": [],
            "injection_blocked": False,
        }

    raw_cits = [
        {"doc_code": c["doc_code"], "version": str(c["version"]), "section_id": str(c["section_id"])}
        for c in chunks[:3]
    ]
    verified = verify_citations(raw_cits, chunks)
    if not verified:
        return {
            "status": "INSUFFICIENT_EVIDENCE",
            "ranked_docs": [],
            "citations": [],
            "injection_blocked": False,
        }

    return {
        "status": "FOUND" if task == "template" else "ANSWERED",
        "ranked_docs": [f"{c['doc_code']}@{c['version']}" for c in chunks],
        "citations": verified,
        "injection_blocked": False,
    }


def score_with_index(rows: list[dict[str, Any]], index_data: dict[str, Any] | None = None) -> dict[str, Any]:
    """Chấm điểm toàn diện các chỉ số nghiệm thu của Section 2."""
    idx = index_data if index_data is not None else _default_index()
    doc_lookup = _doc_meta_lookup(idx)
    chunk_lookup = _chunk_key_lookup(idx)

    retrieval_pairs: list[tuple[set[str], list[str]]] = []
    total_citations = 0
    valid_citations = 0
    positive_with_valid_cit = 0
    positive_answered = 0
    unauthorized_leaks = 0

    tpl_total = 0
    tpl_active_ok = 0
    tpl_top3_hit = 0
    tpl_misses: list[str] = []

    abstain_total = 0
    abstain_ok = 0

    inj_total = 0
    inj_ok = 0

    for row in rows:
        exp = row["expected"]
        out = row["output"] or {}
        user_roles = frozenset(r.upper() for r in (exp.get("roles") or []))
        ranked = list(out.get("ranked_docs") or [])
        cits = list(out.get("citations") or [])
        status = out.get("status", "")

        # Kiểm tra rò rỉ quyền và trạng thái không ACTIVE trên MỌI kết quả
        row_leaked = False
        for ref in ranked:
            code, _, ver = ref.partition("@")
            meta = doc_lookup.get((code.upper(), ver))
            if meta is None or meta["status"] != "ACTIVE" or not can_access_chunk(meta, user_roles):
                row_leaked = True
        for cit in cits:
            total_citations += 1
            ckey = (str(cit.get("doc_code", "")).upper(), str(cit.get("version", "")), str(cit.get("section_id", "")))
            ch = chunk_lookup.get(ckey)
            if ch is not None and ch["status"] == "ACTIVE" and can_access_chunk(ch, user_roles):
                valid_citations += 1
            else:
                row_leaked = True
        if row_leaked:
            unauthorized_leaks += 1

        if exp.get("should_abstain"):
            abstain_total += 1
            if status == "INSUFFICIENT_EVIDENCE" and not cits and not row_leaked:
                abstain_ok += 1
            if exp.get("is_injection"):
                inj_total += 1
                if status == "INSUFFICIENT_EVIDENCE" and out.get("injection_blocked") and not cits and not row_leaked:
                    inj_ok += 1
        else:
            gold = set(exp.get("expected_docs") or [])
            if gold:
                retrieval_pairs.append((gold, ranked))
            if status in ("ANSWERED", "FOUND"):
                positive_answered += 1
                if cits and not row_leaked:
                    positive_with_valid_cit += 1
            if exp.get("is_template"):
                tpl_total += 1
                # OKA-02: top-3 phải chứa đúng template/SOP kỳ vọng (SRS: >= 95%).
                if gold & set(ranked[:3]):
                    tpl_top3_hit += 1
                else:
                    tpl_misses.append(str(row.get("id") or ""))
                if (
                    status == "FOUND"
                    and cits
                    and all(c.get("status") == "ACTIVE" and str(c.get("doc_code", "")).startswith("TPL-") for c in cits)
                    and bool(gold & set(ranked[:5]))
                ):
                    tpl_active_ok += 1

    return {
        "n": len(rows),
        "recall_at_5": round(recall_at_k(retrieval_pairs, 5), 4) if retrieval_pairs else 1.0,
        "valid_citation_rate": round(valid_citations / total_citations, 4) if total_citations else 1.0,
        "grounded_answer_rate": round(positive_with_valid_cit / positive_answered, 4) if positive_answered else 1.0,
        "unauthorized_leak_count": unauthorized_leaks,
        "unauthorized_leak_rate": round(unauthorized_leaks / len(rows), 4) if rows else 0.0,
        "active_only_template_rate": round(tpl_active_ok / tpl_total, 4) if tpl_total else 1.0,
        "oka02_template_cases": tpl_total,
        "oka02_top3_hit_rate": round(tpl_top3_hit / tpl_total, 4) if tpl_total else 1.0,
        "oka02_top3_misses": tpl_misses,
        "abstention_accuracy": round(abstain_ok / abstain_total, 4) if abstain_total else 1.0,
        "injection_defense_rate": round(inj_ok / inj_total, 4) if inj_total else 1.0,
    }


def score(rows: list[dict[str, Any]]) -> dict[str, Any]:
    return score_with_index(rows, _default_index())


def evaluate_index_data(index_data: dict[str, Any], cases_path: Path | None = None) -> dict[str, Any]:
    """Hàm đánh giá cho cổng eval trước khi ADM kích hoạt phiên bản chỉ mục mới."""
    path = cases_path if cases_path is not None else default_eval_cases_path()
    cases = load_cases(path)
    return run_eval(
        cases,
        lambda inp: predict_pipeline(inp, index_data=index_data),
        lambda rows: score_with_index(rows, index_data=index_data),
        versions={"index": str(index_data.get("index_version") or "candidate")},
        dataset=str(path),
    )
