"""Ví dụ tối thiểu: phân loại dịch vụ bằng từ khóa làm baseline không dùng ML (yêu cầu chung cho mô hình).

AI2 thay `predict` bằng pipeline thật và giữ hàm này làm baseline để so sánh.
"""

from ai_eval.metrics import confusion_matrix, macro_f1

KEYWORDS = {"RENTAL": ("thuê xe", "thuê"), "WAREHOUSE": ("kho", "lưu"), "TRANSPORT": ("chở", "giao", "vận chuyển")}


def predict(inp: dict) -> dict:
    text = inp["text"].casefold()
    for label, words in KEYWORDS.items():
        if any(w in text for w in words):
            return {"service_type": label}
    return {"service_type": "UNKNOWN"}


def score(rows: list[dict]) -> dict:
    pairs = [(r["expected"]["service_type"], r["output"]["service_type"]) for r in rows]
    return {"macro_f1": macro_f1(pairs), "confusion": confusion_matrix(pairs), "n": len(pairs)}
