"""Baseline rule-only cho bộ smoke IDP; không dùng model hay OCR."""

from __future__ import annotations

import re

from ai_eval.metrics import field_scores, macro_f1

TYPE_RULES = (
    ("QUOTE", ("báo giá", "quotation", "quote")),
    ("CUSTOMER_APPROVAL", ("xác nhận chấp thuận", "khách hàng đồng ý", "chấp thuận báo giá")),
    ("DELIVERY_PROOF", ("biên bản giao nhận", "phiếu giao hàng", "đã nhận hàng", "người nhận")),
    ("WAREHOUSE_RECEIPT", ("phiếu nhập kho", "phiếu xuất kho", "mã lô kho", "biên bản nhập kho")),
    ("RENTAL_HANDOVER", ("biên bản bàn giao xe", "bàn giao xe", "số km công tơ mét", "xe thuê")),
    ("INVOICE", ("hóa đơn", "hoá đơn", "mã số thuế", "thuế suất")),
    ("PAYMENT_PROOF", ("ủy nhiệm chi", "uy nhiem chi", "biên lai thanh toán", "mã giao dịch")),
    ("INCIDENT_REPORT", ("biên bản sự cố", "báo cáo sự cố", "mô tả sự cố", "hư hỏng hàng")),
    ("OTHER", ("văn bản thông báo nghiệp vụ", "công văn điều phối nội bộ", "phiếu xác nhận khác")),
)


def predict(case_input: dict) -> dict:
    text = str(case_input.get("text") or "").casefold()
    label = next((name for name, phrases in TYPE_RULES if any(p in text for p in phrases)), "UNKNOWN")
    code = re.search(r"\b(?:ORD|TRP|RNT|LOT|QTE)-\d{6}\b", text, flags=re.I)
    date = re.search(r"\b\d{2}/\d{2}/\d{4}\b", text)
    amount = re.search(r"\b(?:tổng tiền|thành tiền|số tiền)\s*[:=]?\s*([\d.,]+)\s*(?:vnd|đồng|đ)?", text)
    return {"document_type": label, "fields": {
        "reference_code": code.group(0).upper() if code else None,
        "date": date.group(0) if date else None,
        "amount_vnd": amount.group(1).replace(".", "").replace(",", "") if amount else None,
    }}


def score(rows: list[dict]) -> dict:
    type_pairs = [(r["expected"]["document_type"], r["output"]["document_type"]) for r in rows]
    field_rows = [(r["expected"]["fields"], r["output"]["fields"]) for r in rows]
    return {"classification_macro_f1": macro_f1(type_pairs),
            "field_scores": field_scores(field_rows, ("reference_code", "date", "amount_vnd"))}
