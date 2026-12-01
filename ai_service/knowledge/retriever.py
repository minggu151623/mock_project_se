"""Truy xuất tài liệu nghiệp vụ theo vai trò (Role-safe Hybrid BM25 Retriever).

Nguyên tắc bảo mật cốt lõi:
- Lọc quyền đọc (classification + roles) và trạng thái tài liệu (ACTIVE) TRƯỚC khi xếp hạng.
- Không bao giờ đưa đoạn trích từ tài liệu trái vai trò vào điểm số hay prompt gửi model.
- Thuần Python, không phụ thuộc thư viện ML hay API embedding ngoài, tái lập 100% khi chạy eval.
"""

from __future__ import annotations

import math
import re
import unicodedata
from collections import Counter
from typing import Any, Iterable

_TOKEN_RE = re.compile(r"[a-zA-Z0-9À-ỹ]+(?:-[a-zA-Z0-9]+)*", re.UNICODE)
_CODE_RE = re.compile(
    r"\b(?:ORG|POL|SOP|TPL|FAQ|WEB)-[A-Z0-9]+(?:-[A-Z0-9]+)*\b"
    r"|\b(?:BR|SAL|TRN|RNT|WHS|PAY|PUB|ADM|NFR|OKA|SRI|IDP|WAA|MAA)-\d+\b"
    r"|\bAI-NFR-\d+\b",
    re.IGNORECASE,
)

# Từ dừng tiếng Việt thông dụng để giảm nhiễu BM25 và tính độ phủ từ khóa chính xác hơn.
STOPWORDS = frozenset({
    "la", "cua", "va", "cac", "nhung", "cho", "voi", "trong", "khi", "co", "duoc", "khong",
    "hay", "hoac", "nhu", "the", "nao", "gi", "bao", "nhieu", "de", "tu", "den", "tai",
    "ve", "theo", "nay", "do", "sau", "truoc", "mot", "nhieu", "can", "phai", "bi", "se",
    "da", "dang", "toi", "ban", "chung", "minh", "anh", "chi", "em", "xin", "hoi", "vui",
    "long", "biet", "neu", "thi", "ma", "o", "tren", "duoi", "ra", "vao", "qua", "lai",
    "them", "bot", "con", "het", "chi", "nhung", "moi", "tat", "ca", "cung", "nhu", "vay",
})

# Nhận diện câu hỏi đòi hỏi dữ liệu vận hành hiện thời (giá cụ thể, tồn thực tế, số dư cụ thể của một mã hồ sơ).
_LIVE_DATA_PATTERNS = (
    re.compile(r"\b(?:ord|trp|rnt|lot|req|quo|cus)-\d{4,}\b.*(?:bao nhiêu|mấy|còn nợ|tồn kho|trạng thái|ở đâu|giá)", re.I),
    re.compile(r"(?:hôm nay|hiện tại|lúc này|ngay bây giờ).*(?:bao nhiêu tiền|giá cước|tồn bao nhiêu|còn trống xe|nợ bao nhiêu|lịch xe)", re.I),
    re.compile(r"(?:xe biển số|biển số)\s+\d{2}[a-z]-?\d+", re.I),
    re.compile(r"\b(?:giá cước|báo giá cụ thể|số tiền phải trả)\b.*(?:từ|đi|tuyến).*(?:bao nhiêu|vnđ|vnd|đồng)", re.I),
)


def strip_accents(text: str) -> str:
    text = text.replace("đ", "d").replace("Đ", "D")
    decomposed = unicodedata.normalize("NFD", text)
    return "".join(ch for ch in decomposed if unicodedata.category(ch) != "Mn")


def tokenize_exact(text: str) -> list[str]:
    return [m.group(0).casefold() for m in _TOKEN_RE.finditer(text or "")]


def tokenize_ascii(text: str) -> list[str]:
    return [m.group(0).casefold() for m in _TOKEN_RE.finditer(strip_accents(text or ""))]


def content_tokens_ascii(text: str) -> list[str]:
    return [t for t in tokenize_ascii(text) if len(t) >= 2 and t not in STOPWORDS]


def make_bigrams(tokens: list[str]) -> list[str]:
    return [f"{tokens[i]}_{tokens[i + 1]}" for i in range(len(tokens) - 1)]


def extract_codes(text: str) -> set[str]:
    return {m.group(0).upper() for m in _CODE_RE.finditer(text or "")}


def asks_for_live_operational_data(query: str) -> bool:
    """Phát hiện câu hỏi đòi số liệu hiện thời (tồn, công nợ, giá cụ thể, lịch xe trực tiếp)."""
    q = (query or "").strip()
    return any(p.search(q) for p in _LIVE_DATA_PATTERNS)


def can_access_chunk(chunk: dict[str, Any], user_roles: frozenset[str]) -> bool:
    """Kiểm tra quyền đọc tài liệu ở mức chunk (chạy TRƯỚC mọi bước truy xuất)."""
    if chunk.get("classification") == "PUBLIC":
        return True
    allowed = frozenset(chunk.get("roles") or ())
    return bool(allowed & user_roles)


def build_chunk_index_entry(chunk: dict[str, Any]) -> dict[str, Any]:
    """Tính sẵn bộ token và tần suất để lưu vào snapshot index (tăng tốc truy xuất)."""
    header_text = " ".join([
        chunk["doc_code"],
        chunk["title"],
        chunk["section_id"],
        chunk["section_title"],
        chunk["section_path"],
        " ".join(chunk.get("srs_refs") or ()),
    ])
    full_text = f"{header_text}\n{chunk['text']}"
    exact = tokenize_exact(full_text)
    ascii_toks = tokenize_ascii(full_text)
    header_ascii = set(content_tokens_ascii(header_text))
    bg = make_bigrams(content_tokens_ascii(full_text))
    codes = sorted(extract_codes(full_text) | {chunk["doc_code"].upper()} | {s.upper() for s in chunk.get("srs_refs") or ()})
    return {
        **chunk,
        "_tf_exact": dict(Counter(exact)),
        "_tf_ascii": dict(Counter(ascii_toks)),
        "_tf_bigram": dict(Counter(bg)),
        "_header_ascii": sorted(header_ascii),
        "_codes": codes,
        "_dl_exact": len(exact),
        "_dl_ascii": len(ascii_toks),
    }


def compute_corpus_stats(entries: list[dict[str, Any]]) -> dict[str, Any]:
    df_exact: Counter[str] = Counter()
    df_ascii: Counter[str] = Counter()
    df_bigram: Counter[str] = Counter()
    total_exact = 0
    total_ascii = 0
    for e in entries:
        df_exact.update(e["_tf_exact"].keys())
        df_ascii.update(e["_tf_ascii"].keys())
        df_bigram.update(e["_tf_bigram"].keys())
        total_exact += e["_dl_exact"]
        total_ascii += e["_dl_ascii"]
    n = max(len(entries), 1)
    return {
        "n_chunks": len(entries),
        "avg_dl_exact": total_exact / n,
        "avg_dl_ascii": total_ascii / n,
        "df_exact": dict(df_exact),
        "df_ascii": dict(df_ascii),
        "df_bigram": dict(df_bigram),
    }


def _bm25(query_tokens: list[str], tf: dict[str, int], dl: int, avg_dl: float,
          df: dict[str, int], n_docs: int, k1: float = 1.4, b: float = 0.7) -> float:
    if not query_tokens or dl <= 0 or n_docs <= 0:
        return 0.0
    score = 0.0
    avg = max(avg_dl, 1.0)
    for tok in set(query_tokens):
        f = tf.get(tok, 0)
        if f <= 0:
            continue
        doc_freq = df.get(tok, 0)
        idf = math.log(1.0 + (n_docs - doc_freq + 0.5) / (doc_freq + 0.5))
        score += idf * (f * (k1 + 1.0)) / (f + k1 * (1.0 - b + b * dl / avg))
    return score


def retrieve(
    index_data: dict[str, Any],
    query: str,
    *,
    user_roles: frozenset[str],
    top_k: int = 5,
    doc_types: Iterable[str] | None = None,
    allowed_statuses: frozenset[str] = frozenset({"ACTIVE"}),
    min_score: float = 4.5,
    min_idf_coverage: float = 0.38,
) -> list[dict[str, Any]]:
    """Truy xuất top-k đoạn trích được phép đọc theo vai trò người dùng."""
    q = (query or "").strip()
    if not q:
        return []

    wanted_types = {t.upper() for t in doc_types} if doc_types else None
    chunks = index_data.get("chunks") or []
    stats = index_data.get("stats") or {}

    # 1) PRE-FILTER cứng theo vai trò và trạng thái TRƯỚC khi chấm điểm!
    eligible = [
        c for c in chunks
        if c.get("status") in allowed_statuses
        and (wanted_types is None or c.get("doc_type") in wanted_types)
        and can_access_chunk(c, user_roles)
    ]
    if not eligible:
        return []

    q_exact = tokenize_exact(q)
    q_ascii = content_tokens_ascii(q) or tokenize_ascii(q)
    q_bigrams = make_bigrams(q_ascii)
    q_codes = extract_codes(q)
    wants_table = any(w in q_ascii for w in ("bang", "truong", "muc", "danh", "vai", "loai", "bieu", "mau", "ma"))

    # Nếu câu hỏi nêu đích danh mã tài liệu (ORG/POL/SOP/TPL/FAQ/WEB) nhưng không thuộc tập tài liệu được phép đọc,
    # trả rỗng (cùng hành vi cho tài liệu không tồn tại và tài liệu trái quyền -> không lộ sự tồn tại).
    doc_code_prefixes = ("ORG-", "POL-", "SOP-", "TPL-", "FAQ-", "WEB-")
    explicit_doc_codes = {code for code in q_codes if code.startswith(doc_code_prefixes)}
    if explicit_doc_codes:
        eligible_doc_codes = {c["doc_code"].upper() for c in eligible}
        if not (explicit_doc_codes & eligible_doc_codes):
            return []

    n_docs = max(int(stats.get("n_chunks") or len(chunks)), 1)
    avg_dl_exact = float(stats.get("avg_dl_exact") or 100.0)
    avg_dl_ascii = float(stats.get("avg_dl_ascii") or 100.0)
    df_exact = stats.get("df_exact") or {}
    df_ascii = stats.get("df_ascii") or {}
    df_bigram = stats.get("df_bigram") or {}

    q_ascii_set = set(q_ascii)
    term_idfs = {
        tok: math.log(1.0 + (n_docs - df_ascii.get(tok, 0) + 0.5) / (df_ascii.get(tok, 0) + 0.5))
        for tok in q_ascii_set
    }
    total_idf = sum(term_idfs.values()) or 1.0

    scored: list[tuple[float, float, dict[str, Any]]] = []
    for c in eligible:
        s_exact = _bm25(q_exact, c["_tf_exact"], c["_dl_exact"], avg_dl_exact, df_exact, n_docs)
        s_ascii = _bm25(q_ascii, c["_tf_ascii"], c["_dl_ascii"], avg_dl_ascii, df_ascii, n_docs)
        s_bg = _bm25(q_bigrams, c["_tf_bigram"], max(len(c["_tf_bigram"]), 1), 60.0, df_bigram, n_docs)

        # Thưởng khớp tiêu đề / mã tài liệu / mã SRS
        header_hits = len(q_ascii_set & set(c["_header_ascii"]))
        header_bonus = 1.15 * header_hits

        chunk_codes = set(c["_codes"])
        code_bonus = 0.0
        if q_codes:
            if c["doc_code"].upper() in q_codes:
                code_bonus += 7.5
            shared_codes = q_codes & chunk_codes
            if shared_codes:
                code_bonus += 3.5 * len(shared_codes)

        table_bonus = 0.35 if (wants_table and c.get("has_table")) else 0.0
        total = s_exact + 0.70 * s_ascii + 1.10 * s_bg + header_bonus + code_bonus + table_bonus

        matched_idf = sum(w for tok, w in term_idfs.items() if c["_tf_ascii"].get(tok, 0) > 0)
        idf_coverage = matched_idf / total_idf
        if explicit_doc_codes and c["doc_code"].upper() in explicit_doc_codes:
            idf_coverage = max(idf_coverage, 1.0)
        elif code_bonus > 0 and not explicit_doc_codes:
            idf_coverage = max(idf_coverage, 0.75)

        if total >= min_score and idf_coverage >= min_idf_coverage:
            scored.append((total, idf_coverage, c))

    scored.sort(key=lambda item: (-item[0], -item[1], item[2]["doc_code"], item[2]["section_id"]))

    results: list[dict[str, Any]] = []
    for score, coverage, c in scored[:top_k]:
        results.append({
            "chunk_id": c["chunk_id"],
            "doc_code": c["doc_code"],
            "doc_type": c["doc_type"],
            "title": c["title"],
            "version": c["version"],
            "status": c["status"],
            "effective_date": c["effective_date"],
            "classification": c["classification"],
            "roles": list(c["roles"]),
            "srs_refs": list(c["srs_refs"]),
            "source_kind": c["source_kind"],
            "section_id": c["section_id"],
            "section_title": c["section_title"],
            "section_path": c["section_path"],
            "has_table": c["has_table"],
            "text": c["text"],
            "score": round(score, 4),
            "coverage": round(coverage, 4),
        })
    return results
