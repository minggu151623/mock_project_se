---
code: POL-RNT-001
title: Chính sách giữ xe, bàn giao, nhận lại và xử lý trả muộn dịch vụ thuê xe
version: "1.0"
status: ACTIVE
effective_date: 2026-10-01
supersedes: ""
classification: INTERNAL
roles: [DSP, SAL, MGR]
srs_refs: [RNT-01, RNT-02, RNT-03, RNT-04, RNT-05]
owner: Process Owner
---

# 1. Luồng trạng thái hồ sơ thuê xe
## 1.1 Chuỗi bước thực hiện
- Luồng bắt buộc: `UNASSIGNED` → `RESERVED` → `HANDED_OVER` → `RETURNED` → `COMPLETED`.
- Khi đổi xe hoặc hủy giữ xe ở trạng thái `RESERVED`, điều phối (`DSP`) bắt buộc nhập lý do nội bộ (`reason`) và ghi chú thông báo khách (`customer_note`).

# 2. Biên bản kiểm tra bàn giao/nhận lại và quy tắc trả muộn
## 2.1 Thông tin bắt buộc trên biên bản kiểm tra
- Cả hai biên bản bàn giao (`HANDOVER`) và nhận lại (`RETURN`) bắt buộc ghi nhận: thời điểm thực tế, người nhận/người trả, số công-tơ-mét (`odometer_km` ≥ 0), tình trạng thân vỏ, mức nhiên liệu và danh mục phụ kiện đi kèm.
- Biên bản đã xác nhận không được sửa hoặc xóa; mọi thông tin phát sinh thêm phải ghi thành ghi chú bổ sung (`notes`) có tác giả và dấu thời gian.

## 2.2 Quy tắc xử lý trả xe muộn (RNT-04)
- Khi khách trả xe sau thời điểm `planned_end`, hệ thống chỉ hiển thị số phút vượt (`late_minutes`) để đối chiếu.
- **Không tự động tính tiền phạt trả muộn** trong phân hệ thuê xe; nếu có thu thêm phí quá giờ hoặc hư hỏng, lập đề nghị phụ phí qua quy trình `SAL-08` để `MGR` phê duyệt.
