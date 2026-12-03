"""Owner-configurable IDP labels and deterministic validation rules."""

from __future__ import annotations

import json
import os
from datetime import date

from ..errors import ValidationFailed


DEFAULT_DOCUMENT_TYPES = (
    "QUOTE",
    "CUSTOMER_APPROVAL",
    "DELIVERY_PROOF",
    "WAREHOUSE_RECEIPT",
    "RENTAL_HANDOVER",
    "INVOICE",
    "PAYMENT_PROOF",
    "INCIDENT_REPORT",
    "OTHER",
    "UNKNOWN",
)


def document_types() -> tuple[str, ...]:
    raw = os.getenv("AI_IDP_DOCUMENT_TYPES_JSON")
    if not raw:
        return DEFAULT_DOCUMENT_TYPES
    try:
        values = json.loads(raw)
        if not isinstance(values, list) or not values or any(not isinstance(v, str) or not v.strip() for v in values):
            raise ValueError
        normalized = tuple(dict.fromkeys(v.strip().upper() for v in values))
        if "UNKNOWN" not in normalized:
            normalized += ("UNKNOWN",)
        return normalized
    except (json.JSONDecodeError, ValueError) as exc:
        raise ValidationFailed("Cấu hình loại chứng từ không hợp lệ.", details={"feature": "ai3_document_processing"}) from exc


def required_fields_by_type() -> dict[str, list[str]]:
    """No mandatory fields are assumed until the Process Owner approves profiles."""
    raw = os.getenv("AI_IDP_REQUIRED_FIELDS_JSON")
    if not raw:
        return {}
    try:
        value = json.loads(raw)
        if not isinstance(value, dict) or any(
            not isinstance(kind, str) or not isinstance(fields, list)
            or any(not isinstance(field, str) or not field.strip() for field in fields)
            for kind, fields in value.items()
        ):
            raise ValueError
        return {kind.strip().upper(): [field.strip() for field in fields] for kind, fields in value.items()}
    except (json.JSONDecodeError, ValueError) as exc:
        raise ValidationFailed("Cấu hình checklist chứng từ không hợp lệ.", details={"feature": "ai3_document_processing"}) from exc


def active_templates_by_type(as_of: date | None = None) -> dict[str, dict]:
    """Load versioned, access-scoped ACTIVE templates approved by the Process Owner.

    The legacy required-fields setting remains supported for compatibility, but is
    not treated as a versioned template and therefore cannot supply template metadata.
    """
    raw = os.getenv("AI_IDP_TEMPLATES_JSON")
    if not raw:
        return {}
    try:
        value = json.loads(raw)
        if not isinstance(value, dict):
            raise ValueError
        active = {}
        for kind, item in value.items():
            if not isinstance(kind, str) or not isinstance(item, dict):
                raise ValueError
            template_id = item.get("template_id")
            version = item.get("version")
            status = str(item.get("status", "")).upper()
            effective_from = item.get("effective_from")
            effective_until = item.get("effective_until")
            access_scope = item.get("access_scope")
            required = item.get("required_fields")
            blocking = item.get("blocking_fields", [])
            warning = item.get("warning_fields", [])
            optional = item.get("optional_fields", [])
            tolerance = item.get("amount_tolerance_vnd", 0)
            if not isinstance(template_id, str) or not template_id.strip():
                raise ValueError
            if not isinstance(version, str) or not version.strip():
                raise ValueError
            if status not in {"ACTIVE", "INACTIVE", "DRAFT"}:
                raise ValueError
            start_date = date.fromisoformat(effective_from)
            end_date = date.fromisoformat(effective_until) if effective_until else None
            if end_date is not None and end_date < start_date:
                raise ValueError
            if (not isinstance(access_scope, list) or not access_scope
                    or any(not isinstance(scope, str) or not scope.strip() for scope in access_scope)):
                raise ValueError
            lists = (required, blocking, warning, optional)
            if any(not isinstance(fields, list) or any(not isinstance(name, str) or not name.strip()
                                                       for name in fields) for fields in lists):
                raise ValueError
            required_set = {name.strip() for name in required}
            if not set(blocking).issubset(required_set):
                raise ValueError
            if not isinstance(tolerance, int) or tolerance < 0:
                raise ValueError
            in_effect = as_of is None or (start_date <= as_of and (end_date is None or as_of <= end_date))
            if status == "ACTIVE" and in_effect:
                active[kind.strip().upper()] = {
                    "template_id": template_id.strip(), "version": version.strip(),
                    "status": status, "effective_from": effective_from,
                    "effective_until": effective_until,
                    "access_scope": [scope.strip() for scope in access_scope],
                    "required_fields": [name.strip() for name in required],
                    "blocking_fields": [name.strip() for name in blocking],
                    "warning_fields": [name.strip() for name in warning],
                    "optional_fields": [name.strip() for name in optional],
                    "amount_tolerance_vnd": tolerance,
                }
        return active
    except (json.JSONDecodeError, TypeError, ValueError) as exc:
        raise ValidationFailed("Cấu hình template IDP không hợp lệ.", details={"feature": "ai3_document_processing"}) from exc


def amount_tolerance_vnd() -> int:
    try:
        value = int(os.getenv("AI_IDP_AMOUNT_TOLERANCE_VND", "0"))
        if value < 0:
            raise ValueError
        return value
    except ValueError as exc:
        raise ValidationFailed("Dung sai số tiền phải là số nguyên không âm.", details={"feature": "ai3_document_processing"}) from exc


def confidence_threshold() -> float:
    try:
        value = float(os.getenv("AI_IDP_REVIEW_CONFIDENCE", "0.80"))
        if not 0 <= value <= 1:
            raise ValueError
        return value
    except ValueError as exc:
        raise ValidationFailed("Ngưỡng tin cậy IDP phải nằm trong khoảng 0..1.", details={"feature": "ai3_document_processing"}) from exc
