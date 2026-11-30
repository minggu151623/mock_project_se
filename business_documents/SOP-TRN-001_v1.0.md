---
code: SOP-TRN-001
title: Quy trình điều phối, thực hiện chuyến vận tải và xử lý sự cố
version: "1.0"
status: SUPERSEDED
effective_date: 2026-09-01
supersedes: ""
classification: INTERNAL
roles: [DSP, SAL, MGR]
srs_refs: [TRN-02, TRN-03, TRN-04, TRN-05]
owner: Process Owner
---

# 1. Điều phối phân công chuyến
## 1.1 Gán xe và tài xế
- Kiểm tra lịch trống xe và tài xế phù hợp tải trọng rồi tạo phân công chuyến (`ASSIGNED`).

# 2. Ghi nhận mốc vận chuyển và sự cố
## 2.1 Cập nhật mốc thực tế
- Điều phối cập nhật tuần tự các mốc: `PICKED_UP`, `IN_TRANSIT`, `DELIVERED`, `COMPLETED`.

## 2.2 Xử lý sự cố cơ bản (Phiên bản cũ 1.0)
- Khi có sự cố trễ giờ, hỏng xe hoặc hư hại hàng, điều phối tạo bản ghi sự cố trên chuyến và ghi chú xử lý nội bộ.
- (Bản cũ 1.0 chưa quy định rõ mốc phân cấp báo cáo Quản lý `MGR` đối với sự cố hư hỏng/mất hàng và chưa bắt buộc dùng biểu mẫu `TPL-TRN-001` bản 1.1.)
