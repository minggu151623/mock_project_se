---
code: SOP-SAL-001
title: Quy trình tiếp nhận yêu cầu, làm rõ thông tin, báo giá và chốt đơn dịch vụ
version: "1.0"
status: ACTIVE
effective_date: 2026-10-01
supersedes: ""
classification: INTERNAL
roles: [SAL, MGR]
srs_refs: [SAL-01, SAL-02, SAL-03, SAL-04, SAL-05]
owner: Process Owner
---

# 1. Bước 1 – Tiếp nhận và gán phụ trách yêu cầu
## 1.1 Kiểm tra yêu cầu mới (NEW)
- Kiểm tra danh sách yêu cầu ở trạng thái `NEW` (từ website công khai hoặc nhập nội bộ).
- Gán nhân viên kinh doanh (`assigned_to`) đang ở trạng thái `ACTIVE` có vai trò `SAL` và liên kết hoặc tạo mới hồ sơ khách hàng (`CUS-`) sau khi kiểm tra cảnh báo trùng SĐT/email.

# 2. Bước 2 – Làm rõ yêu cầu theo loại dịch vụ (CLARIFYING)
## 2.1 Danh mục thông tin bắt buộc làm rõ
| Loại dịch vụ | Thông tin cần xác nhận trước khi báo giá |
|---|---|
| TRANSPORT | Điểm lấy hàng, điểm giao hàng, thời gian dự kiến, loại hàng và khối lượng (kg) |
| RENTAL | Loại xe yêu cầu, thời gian nhận xe dự kiến, thời gian trả xe dự kiến, địa điểm bàn giao |
| WAREHOUSE | Danh mục mặt hàng, đơn vị tính, số lượng dự kiến, ngày nhập dự kiến, thời gian lưu dự kiến |

- Mọi cuộc gọi, email hoặc gặp trực tiếp trao đổi với khách phải được ghi nhật ký liên hệ (`contacts`) và lưu nội dung làm rõ trên yêu cầu.

# 3. Bước 3 – Lập báo giá, phát hành và chốt đơn (QUOTING → CONFIRMED)
## 3.1 Phát hành và ghi nhận phản hồi khách hàng
- Tạo báo giá nháp (`DRAFT`) gồm các dòng phí, điều khoản và ngày hiệu lực (`valid_until`), rà soát rồi phát hành (`ISSUED`) và xuất PDF (`TPL-SAL-001`).
- Khi khách chấp thuận (`ACCEPTED`), ghi nhận kênh phản hồi và bằng chứng; hệ thống tự động tạo đơn `ORD-` và hồ sơ vận hành (`TRP-`/`RNT-`/`LOT-`). Nếu khách từ chối không đi tiếp, chuyển yêu cầu sang `CLOSED_LOST` kèm lý do.
