"""Baseline không ML và dữ liệu smoke khởi đầu cho SRI-03.

Dataset này chỉ xác nhận runner/metric hoạt động. Cần thay/bổ sung bộ dữ liệu đã được SAL
và Process Owner gắn nhãn trước khi dùng kết quả làm tiêu chí nghiệm thu.
"""

from ai_eval.metrics import confusion_matrix, macro_f1

KEYWORDS = {
    "TRANSPORT": ("vận chuyển", "giao hàng", "chở hàng", "lấy hàng"),
    "RENTAL": ("thuê xe", "thuê xe tải", "mượn xe"),
    "WAREHOUSE": ("kho", "lưu kho", "nhập kho", "xuất kho"),
}


def predict(inp: dict) -> dict:
    text = inp["text"].casefold()
    matches = [label for label, words in KEYWORDS.items() if any(word in text for word in words)]
    return {"service_type": matches[0] if len(matches) == 1 else "UNKNOWN"}


def score(rows: list[dict]) -> dict:
    pairs = [(row["expected"]["service_type"], row["output"]["service_type"]) for row in rows]
    return {"macro_f1": macro_f1(pairs), "confusion_matrix": confusion_matrix(pairs), "n": len(pairs)}
