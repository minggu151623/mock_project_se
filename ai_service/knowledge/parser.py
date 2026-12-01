"""Nạp và tách tài liệu nghiệp vụ (business_documents/) và nội dung website công khai.

Bảo đảm:
- Giữ nguyên metadata chuẩn: code, title, version, status, effective_date, supersedes,
  classification, roles, srs_refs, owner.
- Tách chunk theo heading có số mục và không cắt ngang bảng Markdown.
- Tuyệt đối không trộn nội dung hai phiên bản vào cùng một chunk.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from html.parser import HTMLParser
from pathlib import Path
from typing import Any

from ..auth import ALL_ROLES

VALID_STATUSES = frozenset({"ACTIVE", "SUPERSEDED", "DRAFT"})
VALID_CLASSIFICATIONS = frozenset({"PUBLIC", "INTERNAL"})
DOC_TYPES = frozenset({"ORG", "POL", "SOP", "TPL", "FAQ", "WEB"})

_HEADING_RE = re.compile(r"^(#{1,4})\s+(.+?)\s*$")
_SECTION_NUM_RE = re.compile(r"^(\d+(?:\.\d+)*)(?:[\s.\-–:]+)(.+)$")
_TABLE_SEP_RE = re.compile(r"^\s*\|?\s*:?-{2,}:?\s*(?:\|\s*:?-{2,}:?\s*)+\|?\s*$")
_MAX_CHUNK_CHARS = 1800


@dataclass(frozen=True)
class DocumentMeta:
    code: str
    doc_type: str
    title: str
    version: str
    status: str
    effective_date: str
    supersedes: str
    classification: str
    roles: tuple[str, ...]
    srs_refs: tuple[str, ...]
    owner: str
    source_kind: str  # BUSINESS_DOC | WEBSITE_CMS
    source_path: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "code": self.code,
            "doc_type": self.doc_type,
            "title": self.title,
            "version": self.version,
            "status": self.status,
            "effective_date": self.effective_date,
            "supersedes": self.supersedes,
            "classification": self.classification,
            "roles": list(self.roles),
            "srs_refs": list(self.srs_refs),
            "owner": self.owner,
            "source_kind": self.source_kind,
            "source_path": self.source_path,
        }


@dataclass(frozen=True)
class DocumentChunk:
    chunk_id: str
    doc_code: str
    doc_type: str
    title: str
    version: str
    status: str
    effective_date: str
    supersedes: str
    classification: str
    roles: tuple[str, ...]
    srs_refs: tuple[str, ...]
    owner: str
    source_kind: str
    section_id: str
    section_title: str
    section_path: str
    has_table: bool
    text: str
    content_sha256: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "chunk_id": self.chunk_id,
            "doc_code": self.doc_code,
            "doc_type": self.doc_type,
            "title": self.title,
            "version": self.version,
            "status": self.status,
            "effective_date": self.effective_date,
            "supersedes": self.supersedes,
            "classification": self.classification,
            "roles": list(self.roles),
            "srs_refs": list(self.srs_refs),
            "owner": self.owner,
            "source_kind": self.source_kind,
            "section_id": self.section_id,
            "section_title": self.section_title,
            "section_path": self.section_path,
            "has_table": self.has_table,
            "text": self.text,
            "content_sha256": self.content_sha256,
        }


@dataclass(frozen=True)
class ParsedDocument:
    meta: DocumentMeta
    body: str
    chunks: tuple[DocumentChunk, ...]
    sha256: str


def _strip_inline_comment(raw: str) -> str:
    in_single = False
    in_double = False
    for idx, ch in enumerate(raw):
        if ch == "'" and not in_double:
            in_single = not in_single
        elif ch == '"' and not in_single:
            in_double = not in_double
        elif ch == "#" and not in_single and not in_double:
            return raw[:idx].strip()
    return raw.strip()


def _unquote(val: str) -> str:
    val = val.strip()
    if len(val) >= 2 and ((val[0] == '"' and val[-1] == '"') or (val[0] == "'" and val[-1] == "'")):
        return val[1:-1]
    return val


def _parse_yaml_list(val: str) -> list[str]:
    val = val.strip()
    if not val:
        return []
    if val.startswith("[") and val.endswith("]"):
        inner = val[1:-1].strip()
        if not inner:
            return []
        return [_unquote(part.strip()) for part in inner.split(",") if part.strip()]
    return [_unquote(val)]


def parse_frontmatter(raw_text: str) -> tuple[dict[str, Any], str]:
    """Đọc frontmatter YAML chuẩn ở đầu file Markdown (không cần thư viện ngoài)."""
    text = raw_text.lstrip("\ufeff")
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        raise ValueError("Tài liệu Markdown phải bắt đầu bằng frontmatter '---'.")
    end_idx = None
    for idx in range(1, len(lines)):
        if lines[idx].strip() == "---":
            end_idx = idx
            break
    if end_idx is None:
        raise ValueError("Frontmatter không có dấu đóng '---'.")

    data: dict[str, Any] = {}
    current_list_key: str | None = None
    for line in lines[1:end_idx]:
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if stripped.startswith("- ") and current_list_key is not None:
            data[current_list_key].append(_unquote(_strip_inline_comment(stripped[2:])))
            continue
        current_list_key = None
        if ":" not in line:
            raise ValueError(f"Dòng frontmatter không hợp lệ: {line!r}")
        key, _, rest = line.partition(":")
        key = key.strip()
        val = _strip_inline_comment(rest)
        if key in ("roles", "srs_refs"):
            if not val:
                data[key] = []
                current_list_key = key
            else:
                data[key] = _parse_yaml_list(val)
        else:
            data[key] = _unquote(val)

    body = "\n".join(lines[end_idx + 1 :]).strip()
    return data, body


def _infer_doc_type(code: str) -> str:
    prefix = code.split("-", 1)[0].upper()
    if prefix in DOC_TYPES:
        return prefix
    raise ValueError(f"Mã tài liệu {code!r} không thuộc tiền tố hợp lệ {sorted(DOC_TYPES)}.")


def _validate_meta(data: dict[str, Any], *, source_kind: str, source_path: str) -> DocumentMeta:
    required = ("code", "title", "version", "status", "effective_date", "classification", "owner")
    missing = [k for k in required if not str(data.get(k, "")).strip()]
    if missing:
        raise ValueError(f"Tài liệu {source_path} thiếu trường frontmatter: {', '.join(missing)}")

    code = str(data["code"]).strip().upper()
    doc_type = _infer_doc_type(code)
    version = str(data["version"]).strip()
    status = str(data["status"]).strip().upper()
    if status not in VALID_STATUSES:
        raise ValueError(f"{code}@{version}: status {status!r} không hợp lệ.")

    classification = str(data["classification"]).strip().upper()
    if classification not in VALID_CLASSIFICATIONS:
        raise ValueError(f"{code}@{version}: classification {classification!r} không hợp lệ.")

    raw_roles = [r.strip().upper() for r in (data.get("roles") or []) if str(r).strip()]
    unknown_roles = [r for r in raw_roles if r not in ALL_ROLES]
    if unknown_roles:
        raise ValueError(f"{code}@{version}: vai trò không hợp lệ {unknown_roles}.")
    if classification == "PUBLIC" and raw_roles:
        raise ValueError(f"{code}@{version}: tài liệu PUBLIC phải để roles: [].")
    if classification == "INTERNAL" and not raw_roles:
        raise ValueError(f"{code}@{version}: tài liệu INTERNAL bắt buộc khai báo roles được đọc.")

    srs_refs = tuple(str(r).strip().upper() for r in (data.get("srs_refs") or []) if str(r).strip())
    return DocumentMeta(
        code=code,
        doc_type=doc_type,
        title=str(data["title"]).strip(),
        version=version,
        status=status,
        effective_date=str(data["effective_date"]).strip(),
        supersedes=str(data.get("supersedes") or "").strip(),
        classification=classification,
        roles=tuple(sorted(set(raw_roles))),
        srs_refs=srs_refs,
        owner=str(data["owner"]).strip(),
        source_kind=source_kind,
        source_path=source_path,
    )


def _split_blocks_preserving_tables(section_body: str) -> list[tuple[str, bool]]:
    """Tách đoạn văn trong một mục nhưng luôn giữ nguyên khối bảng Markdown."""
    lines = section_body.splitlines()
    blocks: list[tuple[str, bool]] = []
    buf: list[str] = []
    i = 0
    while i < len(lines):
        line = lines[i]
        is_table_start = (
            "|" in line
            and i + 1 < len(lines)
            and bool(_TABLE_SEP_RE.match(lines[i + 1]))
        )
        if is_table_start:
            if buf:
                text = "\n".join(buf).strip()
                if text:
                    blocks.append((text, False))
                buf = []
            tbl = [lines[i], lines[i + 1]]
            i += 2
            while i < len(lines) and lines[i].strip() and "|" in lines[i]:
                tbl.append(lines[i])
                i += 1
            blocks.append(("\n".join(tbl).strip(), True))
            continue
        if not line.strip():
            if buf:
                text = "\n".join(buf).strip()
                if text:
                    blocks.append((text, False))
                buf = []
        else:
            buf.append(line)
        i += 1
    if buf:
        text = "\n".join(buf).strip()
        if text:
            blocks.append((text, False))
    return blocks


def _extract_section_id(heading_text: str, fallback_idx: int) -> tuple[str, str]:
    m = _SECTION_NUM_RE.match(heading_text.strip())
    if m:
        return m.group(1), m.group(2).strip()
    return f"S{fallback_idx}", heading_text.strip()


def chunk_markdown(meta: DocumentMeta, body: str) -> list[DocumentChunk]:
    """Tách tài liệu thành các chunk gắn chặt với (code, version) và heading có số mục."""
    lines = body.splitlines()
    # Thu thập các mục theo heading
    sections: list[tuple[str, str, str, list[str]]] = []
    heading_stack: list[tuple[int, str]] = []
    cur_sec_id = "0"
    cur_sec_title = meta.title
    cur_sec_path = meta.title
    cur_lines: list[str] = []
    sec_counter = 0

    def flush() -> None:
        text = "\n".join(cur_lines).strip()
        if text:
            sections.append((cur_sec_id, cur_sec_title, cur_sec_path, list(cur_lines)))

    for line in lines:
        m = _HEADING_RE.match(line)
        if m:
            flush()
            cur_lines = []
            level = len(m.group(1))
            raw_heading = m.group(2).strip()
            sec_counter += 1
            cur_sec_id, cur_sec_title = _extract_section_id(raw_heading, sec_counter)
            while heading_stack and heading_stack[-1][0] >= level:
                heading_stack.pop()
            heading_stack.append((level, raw_heading))
            cur_sec_path = " > ".join(h for _, h in heading_stack)
        else:
            cur_lines.append(line)
    flush()

    if not sections and body.strip():
        sections.append(("1", meta.title, meta.title, lines))

    chunks: list[DocumentChunk] = []
    seen_sec_counts: dict[str, int] = {}
    for sec_id, sec_title, sec_path, sec_lines in sections:
        blocks = _split_blocks_preserving_tables("\n".join(sec_lines))
        if not blocks:
            continue
        occ = seen_sec_counts.get(sec_id, 0) + 1
        seen_sec_counts[sec_id] = occ
        unique_sec_id = sec_id if occ == 1 else f"{sec_id}.{occ}"
        # Gom block vào chunk <= _MAX_CHUNK_CHARS, không bao giờ cắt ngang bảng
        grouped: list[tuple[list[str], bool]] = []
        acc_texts: list[str] = []
        acc_has_table = False
        acc_len = 0
        for block_text, is_table in blocks:
            if acc_texts and acc_len + len(block_text) + 2 > _MAX_CHUNK_CHARS:
                grouped.append((acc_texts, acc_has_table))
                acc_texts = []
                acc_has_table = False
                acc_len = 0
            acc_texts.append(block_text)
            acc_has_table = acc_has_table or is_table
            acc_len += len(block_text) + 2
        if acc_texts:
            grouped.append((acc_texts, acc_has_table))

        for part_idx, (part_blocks, has_table) in enumerate(grouped, 1):
            chunk_text = f"[{meta.code} v{meta.version} | Mục {unique_sec_id}: {sec_title}]\n" + "\n\n".join(part_blocks)
            chunk_id = f"{meta.code}@v{meta.version}#{unique_sec_id}" + (f".p{part_idx}" if len(grouped) > 1 else "")
            chunks.append(
                DocumentChunk(
                    chunk_id=chunk_id,
                    doc_code=meta.code,
                    doc_type=meta.doc_type,
                    title=meta.title,
                    version=meta.version,
                    status=meta.status,
                    effective_date=meta.effective_date,
                    supersedes=meta.supersedes,
                    classification=meta.classification,
                    roles=meta.roles,
                    srs_refs=meta.srs_refs,
                    owner=meta.owner,
                    source_kind=meta.source_kind,
                    section_id=unique_sec_id,
                    section_title=sec_title,
                    section_path=sec_path,
                    has_table=has_table,
                    text=chunk_text,
                    content_sha256=hashlib.sha256(chunk_text.encode("utf-8")).hexdigest(),
                )
            )
    return chunks


def parse_markdown_text(raw_text: str, *, source_path: str = "<memory>",
                        source_kind: str = "BUSINESS_DOC") -> ParsedDocument:
    fm, body = parse_frontmatter(raw_text)
    meta = _validate_meta(fm, source_kind=source_kind, source_path=source_path)
    chunks = tuple(chunk_markdown(meta, body))
    sha = hashlib.sha256(raw_text.encode("utf-8")).hexdigest()
    return ParsedDocument(meta=meta, body=body, chunks=chunks, sha256=sha)


def parse_markdown_file(path: Path) -> ParsedDocument:
    raw = path.read_text(encoding="utf-8")
    return parse_markdown_text(raw, source_path=path.name, source_kind="BUSINESS_DOC")


def load_business_documents(docs_dir: Path) -> list[ParsedDocument]:
    """Đọc toàn bộ tài liệu Markdown nghiệp vụ trong `business_documents/` (bỏ qua README.md)."""
    if not docs_dir.exists():
        return []
    docs: list[ParsedDocument] = []
    seen_keys: set[tuple[str, str]] = set()
    for md_path in sorted(docs_dir.glob("*.md")):
        if md_path.name.casefold() == "readme.md":
            continue
        parsed = parse_markdown_file(md_path)
        key = (parsed.meta.code, parsed.meta.version)
        if key in seen_keys:
            raise ValueError(f"Trùng cặp mã và phiên bản tài liệu: {key[0]} v{key[1]}")
        seen_keys.add(key)
        docs.append(parsed)
    return docs


class _HtmlToMarkdown(HTMLParser):
    """Chuyển HTML CMS công khai sang Markdown đơn giản giữ heading, danh sách và bảng."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self._skip = 0
        self._parts: list[str] = []
        self._in_tr = False
        self._row_cells: list[str] = []
        self._cell_buf: list[str] = []
        self._in_cell = False
        self._table_rows: list[list[str]] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        t = tag.lower()
        if t in ("script", "style"):
            self._skip += 1
            return
        if self._skip:
            return
        if t in ("h1", "h2", "h3", "h4"):
            level = int(t[1])
            self._parts.append(f"\n{'#' * level} ")
        elif t == "li":
            self._parts.append("\n- ")
        elif t in ("p", "br", "div", "section"):
            self._parts.append("\n")
        elif t == "table":
            self._table_rows = []
        elif t == "tr":
            self._in_tr = True
            self._row_cells = []
        elif t in ("td", "th") and self._in_tr:
            self._in_cell = True
            self._cell_buf = []

    def handle_endtag(self, tag: str) -> None:
        t = tag.lower()
        if t in ("script", "style") and self._skip:
            self._skip -= 1
            return
        if self._skip:
            return
        if t in ("h1", "h2", "h3", "h4", "p"):
            self._parts.append("\n")
        elif t in ("td", "th") and self._in_cell:
            self._row_cells.append(" ".join("".join(self._cell_buf).split()))
            self._in_cell = False
            self._cell_buf = []
        elif t == "tr" and self._in_tr:
            if any(self._row_cells):
                self._table_rows.append(self._row_cells)
            self._in_tr = False
        elif t == "table" and self._table_rows:
            cols = max(len(r) for r in self._table_rows)
            header = self._table_rows[0] + [""] * (cols - len(self._table_rows[0]))
            lines = [
                "| " + " | ".join(header) + " |",
                "| " + " | ".join(["---"] * cols) + " |",
            ]
            for row in self._table_rows[1:]:
                padded = row + [""] * (cols - len(row))
                lines.append("| " + " | ".join(padded) + " |")
            self._parts.append("\n" + "\n".join(lines) + "\n")
            self._table_rows = []

    def handle_data(self, data: str) -> None:
        if self._skip:
            return
        if self._in_cell:
            self._cell_buf.append(data)
        else:
            self._parts.append(data)

    def to_markdown(self) -> str:
        text = "".join(self._parts)
        text = re.sub(r"\n{3,}", "\n\n", text)
        return text.strip()


def html_to_markdown(html: str) -> str:
    parser = _HtmlToMarkdown()
    parser.feed(html or "")
    parser.close()
    return parser.to_markdown()


def parse_website_contents(items: list[dict[str, Any]]) -> list[ParsedDocument]:
    """Chuyển danh sách bài viết từ `GET /api/public/contents` thành ParsedDocument PUBLIC."""
    docs: list[ParsedDocument] = []
    for item in items:
        slug = re.sub(r"[^A-Za-z0-9]+", "-", str(item.get("slug") or item.get("code") or "item")).strip("-").upper()
        code = f"WEB-{slug}"
        version = str(item.get("version") or "1")
        title = str(item.get("title") or code).strip()
        summary = str(item.get("summary") or "").strip()
        body_md = html_to_markdown(str(item.get("body_html") or ""))
        sections_md = []
        if summary:
            sections_md.append(f"# 0. Tóm tắt\n{summary}")
        if body_md:
            if not _HEADING_RE.search(body_md):
                sections_md.append(f"# 1. Nội dung chi tiết\n{body_md}")
            else:
                sections_md.append(body_md)
        body = "\n\n".join(sections_md).strip() or f"# 1. {title}\n{title}"
        eff = str(item.get("updated_at") or item.get("published_at") or "2026-10-01")[:10]
        meta = DocumentMeta(
            code=code,
            doc_type="WEB",
            title=title,
            version=version,
            status="ACTIVE",
            effective_date=eff,
            supersedes="",
            classification="PUBLIC",
            roles=(),
            srs_refs=("PUB-01",),
            owner="CMS Public Website",
            source_kind="WEBSITE_CMS",
            source_path=f"/api/public/contents/{item.get('slug', '')}",
        )
        chunks = tuple(chunk_markdown(meta, body))
        sha = hashlib.sha256(f"{code}@{version}:{body}".encode("utf-8")).hexdigest()
        docs.append(ParsedDocument(meta=meta, body=body, chunks=chunks, sha256=sha))
    return docs
