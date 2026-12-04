"""Read-only, SAL-reviewed detection of potentially duplicate open requests."""

from __future__ import annotations

import re
import unicodedata
from typing import Any

from .core_client import core_path

OPEN_STATUSES = ("NEW", "CLARIFYING", "QUOTING")
MAX_REQUESTS_TO_SCAN = 400
MAX_CONTENT_DETAILS = 40
PAGE_SIZE = 50

_STOPWORDS = {
    "anh", "chi", "cho", "cua", "can", "dang", "de", "den", "duoc", "em", "giup",
    "hom", "khach", "la", "minh", "mot", "nay", "nhu", "o", "va", "vui", "xin",
    "yeu", "cau", "bao", "gia", "tu", "toi", "ben", "voi", "luc", "ngay", "thang",
    "nam",
}

_SERVICE_FIELDS = {
    "TRANSPORT": (
        "pickup_address", "delivery_address", "cargo_description", "cargo_weight_kg",
        "planned_pickup_at", "committed_end",
    ),
    "RENTAL": (
        "vehicle_type", "min_capacity_kg", "requested_start", "requested_end",
        "purpose", "handover_location",
    ),
    "WAREHOUSE": ("cargo_description", "expected_in_at", "expected_out_at", "lines"),
}


def _normalize(value: Any) -> str:
    text = unicodedata.normalize("NFD", str(value or "").casefold().replace("đ", "d"))
    return "".join(char for char in text if unicodedata.category(char) != "Mn")


def _tokens(value: Any) -> set[str]:
    return {
        token for token in re.findall(r"[a-z0-9]+", _normalize(value))
        if len(token) > 1 and token not in _STOPWORDS
    }


def _digits(value: Any) -> str:
    digits = re.sub(r"\D", "", str(value or ""))
    return "0" + digits[2:] if digits.startswith("84") else digits


def _contact_reasons(contact: dict, evidence: dict, candidate: dict) -> list[str]:
    existing_contact = candidate.get("initial_contact") or {}
    phones = {_digits(contact.get("phone")), _digits(evidence.get("phone", {}).get("value"))}
    phones = {phone for phone in phones if len(phone) >= 9}
    emails = {
        str(value or "").strip().casefold()
        for value in (contact.get("email"), evidence.get("email", {}).get("value"))
    } - {""}
    reasons = []
    existing_phone = _digits(existing_contact.get("phone"))
    if len(existing_phone) >= 9 and existing_phone in phones:
        reasons.append("SAME_PHONE")
    if emails and str(existing_contact.get("email") or "").strip().casefold() in emails:
        reasons.append("SAME_EMAIL")
    if contact.get("customer_code") and candidate.get("customer_code") == contact["customer_code"]:
        reasons.append("SAME_CUSTOMER")
    return reasons


def _service_values(service_type: str, service_data: dict) -> dict[str, str]:
    values = {}
    for field in _SERVICE_FIELDS.get(service_type, ()):
        value = service_data.get(field)
        if value in (None, "", []):
            continue
        if field == "lines" and isinstance(value, list):
            value = " ".join(
                str(part)
                for line in value if isinstance(line, dict)
                for part in (line.get("item_code"), line.get("item_name"))
                if part
            )
        values[field] = str(value)
    return values


def _content_matches(message: str, service_type: str, service_data: dict) -> tuple[list[str], float]:
    message_tokens = _tokens(message)
    matched = []
    total = 0
    for field, value in _service_values(service_type, service_data).items():
        field_tokens = _tokens(value)
        if len(field_tokens) < 2:
            continue
        total += 1
        common = field_tokens & message_tokens
        coverage = len(common) / len(field_tokens)
        if coverage >= 0.75 or (len(field_tokens) >= 4 and len(common) >= 3):
            matched.append(field)
    score = round(len(matched) / total, 2) if total else 0.0
    return matched, score


def _list_open_requests(core, token: str) -> tuple[list[dict], bool]:
    items = []
    truncated = False
    for status in OPEN_STATUSES:
        offset = 0
        while True:
            response = core.get(
                "/api/sales/requests", token,
                params={"status": status, "limit": PAGE_SIZE, "offset": offset},
            )
            batch = response.get("items", [])
            remaining = MAX_REQUESTS_TO_SCAN - len(items)
            if len(batch) > remaining:
                return items + batch[:remaining], True
            items.extend(batch)
            offset += len(batch)
            if len(items) >= MAX_REQUESTS_TO_SCAN and offset < response.get("total", offset):
                return items[:MAX_REQUESTS_TO_SCAN], True
            if len(batch) < PAGE_SIZE or offset >= response.get("total", offset):
                break
    return items, truncated


def find_similar_requests(
    core,
    *,
    token: str,
    message: str,
    contact: dict,
    contact_evidence: dict,
    service_type: str | None = None,
    exclude_code: str | None = None,
) -> dict:
    """Find contact-identical and content-similar candidates; never merges or writes records."""
    requests, list_truncated = _list_open_requests(core, token)
    candidates: dict[str, dict] = {}
    for request in requests:
        code = request.get("code")
        if not code or code == exclude_code:
            continue
        reasons = _contact_reasons(contact, contact_evidence, request)
        if reasons:
            candidates[code] = {
                "code": code,
                "status": request.get("status"),
                "service_type": request.get("service_type"),
                "created_at": request.get("created_at"),
                "reasons": reasons,
                "match_method": "CONTACT",
                "similarity_score": 1.0,
                "matched_fields": [],
            }

    content_candidates = [
        request for request in requests
        if request.get("code") != exclude_code
        and request.get("code") not in candidates
        and (service_type is None or request.get("service_type") == service_type)
    ]
    content_candidates.sort(key=lambda item: str(item.get("created_at") or ""), reverse=True)
    content_truncated = len(content_candidates) > MAX_CONTENT_DETAILS
    checked = 0
    for request in content_candidates[:MAX_CONTENT_DETAILS]:
        existing_type = request.get("service_type")
        if existing_type not in _SERVICE_FIELDS:
            continue
        detail = core.get(core_path("/api/sales/requests/{}", request["code"]), token)
        checked += 1
        matched_fields, score = _content_matches(
            message, existing_type, detail.get("service_data") or {},
        )
        # A suggestion requires multiple independent field matches, or a highly distinctive exact field match.
        distinctive_single = any(
            len(_tokens(value)) >= 4 and len(_tokens(value) & _tokens(message)) >= 4
            for value in _service_values(existing_type, detail.get("service_data") or {}).values()
        )
        if len(matched_fields) < 2 and not distinctive_single:
            continue
        candidates[request["code"]] = {
            "code": request["code"],
            "status": request.get("status"),
            "service_type": existing_type,
            "created_at": request.get("created_at"),
            "reasons": ["CONTENT_SIMILARITY"],
            "match_method": "CONTENT_HEURISTIC",
            "similarity_score": score,
            "matched_fields": matched_fields,
        }

    matches = sorted(
        candidates.values(),
        key=lambda item: (
            item["match_method"] == "CONTACT",
            len(item["reasons"]),
            len(item["matched_fields"]),
            item["created_at"] or "",
        ),
        reverse=True,
    )
    return {
        "matches": matches[:10],
        "checked": len(requests),
        "content_details_checked": checked,
        "truncated": list_truncated or content_truncated,
        "content_scan_truncated": content_truncated,
        "rule": "Yêu cầu đang mở trùng thông tin liên hệ hoặc có ít nhất hai field nội dung tương đồng; chỉ là gợi ý SAL kiểm tra",
        "sources": ["GET /api/sales/requests", "GET /api/sales/requests/{code}"],
    }
