---
code: POL-TRN-001
title: Chính sách quản lý đội xe, phân công và thực hiện chuyến vận tải
version: "1.0"
status: ACTIVE
effective_date: 2026-10-01
supersedes: ""
classification: INTERNAL
roles: [DSP, SAL, MGR]
srs_refs: [TRN-01, TRN-02, TRN-03, TRN-04, TRN-05]
owner: Process Owner
---

# 1. Quy tắc đội xe và chống trùng lịch nguồn lực
## 1.1 Trạng thái xe và tài xế
- Chỉ xe và tài xế đang ở trạng thái `ACTIVE` mới được phân công vào chuyến vận tải; xe đang bảo trì (`MAINTENANCE`) hoặc ngừng hoạt động (`INACTIVE`) không được chọn.
- Khối lượng hàng hóa của chuyến không được vượt tải trọng thiết kế (`capacity_kg`) của xe được gán.
- Một xe hoặc một tài xế không được giữ đồng thời hai lịch trùng khoảng thời gian; hệ thống khóa lịch ở mức giao dịch DB.

# 2. Luồng trạng thái và quy định bằng chứng chuyến vận tải
## 2.1 Chuỗi trạng thái tuần tự bắt buộc
- Luồng trạng thái chuyến: `UNASSIGNED` → `ASSIGNED` → `PICKED_UP` → `IN_TRANSIT` → `DELIVERED` → `COMPLETED`. Nghiêm cấm nhảy cóc bước.
- Trạng thái chỉ thay đổi khi điều phối (`DSP`) ghi nhận sự kiện thực tế do tài xế báo về; hệ thống không tự chuyển trạng thái theo giờ dự kiến.

## 2.2 Quá hạn và sự cố vận tải
- Chuyến vượt quá giờ kết thúc cam kết (`committed_end` hoặc `planned_end`) mà chưa ở trạng thái `DELIVERED`/`COMPLETED`/`CANCELLED` được gắn cờ quá hạn (`overdue`).
- Giao hàng thành công cần ghi tên người nhận và khuyến nghị đính kèm ảnh/PDF biên bản giao nhận (`TRIP_DELIVERY`).
- Khi hoàn tất chuyến (`COMPLETED`), toàn bộ sự cố mở phải được xử lý xong và lịch xe/tài xế được giải phóng tại mốc `released_at`.
