"""Tạo 60 câu hỏi có nhãn: đúng tên, không dấu, và diễn đạt khác."""

import json
import unicodedata
from pathlib import Path

# Chỉ số hiện có ở /api/fe2/dashboard. Câu diễn đạt khác được viết thủ công.
METRICS = {
    "requests_new": ("yêu cầu mới trong kỳ", True, "Trong giai đoạn chọn, có mấy yêu cầu mới được tiếp nhận?"),
    "requests_unassigned": ("yêu cầu chưa phân công", False, "Còn bao nhiêu yêu cầu chưa giao cho nhân viên?"),
    "orders_new": ("đơn xác nhận trong kỳ", True, "Số đơn được xác nhận trong khoảng ngày này là bao nhiêu?"),
    "orders_transport": ("đơn vận tải", False, "Hiện có bao nhiêu đơn dịch vụ vận chuyển?"),
    "orders_rental": ("đơn thuê xe", False, "Tổng số đơn cho thuê xe là mấy?"),
    "orders_warehouse": ("đơn kho", False, "Hiện có mấy đơn dịch vụ kho?"),
    "orders_confirmed": ("đơn đang chờ thực hiện", False, "Có bao nhiêu đơn đã xác nhận nhưng chưa triển khai?"),
    "orders_in_progress": ("đơn đang thực hiện", False, "Hiện có mấy đơn đang xử lý?"),
    "orders_completed": ("đơn đã hoàn tất", False, "Tổng số đơn đã xong là bao nhiêu?"),
    "orders_completed_period": ("đơn hoàn tất trong kỳ", True, "Trong khoảng ngày này, có mấy đơn vừa hoàn thành?"),
    "trips_active": ("chuyến đang thực hiện", False, "Hiện có bao nhiêu chuyến đang chạy?"),
    "trips_overdue": ("chuyến quá hạn", False, "Có mấy chuyến bị trễ tiến độ?"),
    "rentals_active": ("xe thuê đã bàn giao", False, "Số hồ sơ thuê xe đã giao cho khách là bao nhiêu?"),
    "rentals_overdue": ("xe thuê quá hạn", False, "Có bao nhiêu xe thuê trả muộn?"),
    "vehicles_in_use": ("xe đang sử dụng", False, "Có mấy xe đang bận phục vụ?"),
    "vehicles_maintenance": ("xe bảo dưỡng", False, "Số xe đang bảo trì là bao nhiêu?"),
    "lots_stock": ("lô còn hàng", False, "Có mấy lô kho vẫn còn tồn?"),
    "receivables_balance": ("tổng còn phải thu", False, "Tổng tiền khách còn nợ hiện tại là bao nhiêu?"),
    "receivables_overdue": ("đơn quá hạn thanh toán", False, "Có bao nhiêu đơn đã quá hạn thu tiền?"),
    "payments_period": ("thu ròng trong kỳ", True, "Tổng tiền thực thu sau hoàn trả trong khoảng ngày chọn?"),
}


def no_diacritics(value: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", value.replace("đ", "d"))
                   if unicodedata.category(c) != "Mn")


def cases():
    for metric, (title, period, paraphrase) in METRICS.items():
        for question in (f"Cho biết số {title}?", no_diacritics(f"Co bao nhieu {title}?"), paraphrase):
            case = {"question": question, "metric": metric, "role": "MGR",
                    "start": "2026-11-01" if period else None,
                    "end": "2026-12-31" if period else None}
            yield case


if __name__ == "__main__":
    output = Path(__file__).with_name("cases.jsonl")
    output.write_text("".join(json.dumps(c, ensure_ascii=False) + "\n" for c in cases()), encoding="utf-8")
    print(f"Created {len(list(cases()))} cases at {output}")
