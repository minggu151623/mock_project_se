"""Mô tả dashboard Core; không tính số liệu hay tự cấp quyền tại dịch vụ AI."""

# Đối chiếu backend/fe2_reports.py. Mọi bộ lọc quyền và phép tính vẫn do Core thực hiện.
DEFINITIONS = {
    "requests_new": "Yêu cầu đang ở trạng thái NEW và được tạo trong khoảng ngày đã chọn.",
    "requests_unassigned": "Yêu cầu chưa có nhân viên phụ trách, không thuộc trạng thái CONFIRMED hoặc CLOSED_LOST.",
    "orders_new": "Đơn được tạo trong khoảng ngày đã chọn, tính theo created_at và không lọc trạng thái hiện tại.",
    "orders_transport": "Tất cả đơn dịch vụ vận tải (TRANSPORT), không lọc trạng thái.",
    "orders_rental": "Tất cả đơn dịch vụ thuê xe (RENTAL), không lọc trạng thái.",
    "orders_warehouse": "Tất cả đơn dịch vụ kho (WAREHOUSE), không lọc trạng thái.",
    "orders_confirmed": "Đơn đang ở trạng thái đã xác nhận, chờ thực hiện (CONFIRMED).",
    "orders_in_progress": "Đơn đang ở trạng thái thực hiện (IN_PROGRESS).",
    "orders_completed": "Đơn hiện ở trạng thái đã hoàn tất (COMPLETED), không giới hạn ngày hoàn tất.",
    "orders_completed_period": "Đơn hiện ở trạng thái COMPLETED, có sự kiện ORDER_COMPLETED trong khoảng ngày đã chọn.",
    "trips_active": "Chuyến ở trạng thái PICKED_UP, IN_TRANSIT hoặc DELIVERED; có tính chuyến đã giao nhưng chưa đóng.",
    "trips_overdue": "Chuyến ở trạng thái ASSIGNED, PICKED_UP hoặc IN_TRANSIT có giờ cam kết kết thúc đã qua. Không tính chuyến chưa phân công (UNASSIGNED), khác cờ overdue của danh sách chuyến.",
    "rentals_active": "Hồ sơ thuê xe đang ở trạng thái đã bàn giao (HANDED_OVER).",
    "rentals_overdue": "Hồ sơ thuê đã bàn giao (HANDED_OVER), lịch xe đang IN_USE và giờ kết thúc dự kiến đã qua.",
    "vehicles_in_use": "Xe có ít nhất một lịch sử dụng đang ở trạng thái IN_USE.",
    "vehicles_maintenance": "Xe đang ở trạng thái bảo dưỡng (MAINTENANCE).",
    "lots_stock": "Lô đang IN_STORAGE và có ít nhất một dòng hàng còn tồn lớn hơn 0.",
    "receivables_balance": "Tổng tiền còn phải thu của các đơn chưa hủy còn dư nợ dương: giá chốt cộng phụ phí APPROVED, trừ thu ròng sau đảo khoản thu.",
    "receivables_overdue": "Số đơn chưa hủy còn dư nợ dương và ngày đến hạn thanh toán trước ngày hiện tại tại Việt Nam; không phải số tiền nợ.",
    "payments_period": "Tổng tiền thu trừ các khoản đảo, tính theo thời điểm phát sinh khoản thu trong khoảng ngày đã chọn (VND).",
}


def describe(metric: dict) -> dict:
    return {
        "metric": metric["metric"], "title": metric["title"], "period": metric["period"],
        "definition": DEFINITIONS.get(metric["metric"], "Chỉ số do dashboard Core cung cấp; chưa có mô tả chi tiết."),
        "time_scope": ("Theo khoảng ngày, gồm cả ngày bắt đầu và kết thúc, múi giờ Asia/Ho_Chi_Minh."
                       if metric["period"] else "Số liệu hiện tại tại thời điểm tra cứu; không lọc theo ngày."),
    }
