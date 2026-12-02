"""Tạo 30 text fixture tổng hợp cho mỗi nhãn tạm của AI3; không phải ảnh/PDF nghiệm thu."""

from __future__ import annotations

import json
from datetime import date, timedelta
from pathlib import Path

LABELS = {
    "DELIVERY_PROOF": ("ORD", "Biên bản giao nhận hàng"),
    "WAREHOUSE_RECEIPT": ("LOT", "Phiếu nhập kho mã lô kho"),
    "RENTAL_HANDOVER": ("RNT", "Biên bản bàn giao xe thuê"),
    "INVOICE": ("ORD", "Hóa đơn, mã số thuế"),
    "PAYMENT_PROOF": ("ORD", "Ủy nhiệm chi, mã giao dịch"),
    "OTHER": ("ORD", "Văn bản thông báo nghiệp vụ"),
    "UNKNOWN": ("ORD", "Giấy ghi chú không có tên loại"),
}


def build_cases() -> list[dict]:
    cases = []
    for label, (prefix, title) in LABELS.items():
        for index in range(1, 31):
            code = f"{prefix}-{(list(LABELS).index(label) + 1) * 100000 + index:06d}"
            issued = date(2026, 1, 1) + timedelta(days=index - 1)
            date_text = issued.strftime("%d/%m/%Y")
            amount = str(index * 125_000)
            text = f"{title} số {code}, ngày {date_text}. Tổng tiền: {amount} VND."
            if label == "DELIVERY_PROOF":
                text += " Người nhận đã nhận hàng và ký xác nhận."
            elif label == "WAREHOUSE_RECEIPT":
                text += " Hàng được nhập kho theo chứng từ."
            elif label == "RENTAL_HANDOVER":
                text += " Xe thuê được bàn giao và kiểm tra."
            elif label == "INVOICE":
                text += " Mã số thuế 0123456789."
            elif label == "PAYMENT_PROOF":
                text += f" Mã giao dịch TX{index:05d}."
            cases.append({
                "id": f"IDP-{label}-{index:03d}",
                "group": label.lower(),
                "input": {"text": text},
                "expected": {"document_type": label, "fields": {
                    "reference_code": code, "date": date_text, "amount_vnd": amount,
                }},
            })
    return cases


if __name__ == "__main__":
    target = Path(__file__).with_name("cases.jsonl")
    target.write_text("\n".join(json.dumps(case, ensure_ascii=False) for case in build_cases()) + "\n",
                      encoding="utf-8")
    print(f"Wrote {len(build_cases())} synthetic text cases to {target}")
