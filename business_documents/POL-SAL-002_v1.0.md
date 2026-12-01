---
code: POL-SAL-002
title: Chính sách phụ phí phát sinh, thay đổi và hủy đơn dịch vụ (BR-15)
version: "1.0"
status: ACTIVE
effective_date: 2026-10-01
supersedes: ""
classification: INTERNAL
roles: [SAL, MGR]
srs_refs: [SAL-07, SAL-08, BR-15]
owner: Process Owner
---

# 1. Quy định đề nghị và phê duyệt phụ phí (SAL-08)
## 1.1 Quyền đề nghị và phê duyệt
- Các vai trò `SAL`, `DSP` (với đơn vận tải/thuê xe) và `WHS` (với đơn kho) có quyền đề nghị phụ phí phát sinh kèm số tiền nguyên dương, lý do rõ ràng và ít nhất một tệp/mã bằng chứng (`evidence`).
- Chỉ Quản lý (`MGR`) có quyền phê duyệt hoặc từ chối phụ phí. Phụ phí chỉ cộng vào số phải thu của đơn sau khi được `MGR` phê duyệt (`APPROVED`).
- Đơn hàng đang còn phụ phí ở trạng thái chờ duyệt (`PENDING`) không được đóng hoàn tất cuối cùng cho đến khi `MGR` xử lý xong.

# 2. Quy tắc thay đổi và hủy đơn dịch vụ (BR-15)
## 2.1 Điều kiện hủy đơn hợp lệ
- Chỉ `MGR` có quyền thực hiện hủy đơn dịch vụ kèm lý do bắt buộc.
- Đơn chỉ được phép hủy khi hồ sơ vận hành chưa bước vào giai đoạn thực hiện không thể đảo ngược (chuyến vận tải chưa `PICKED_UP`, xe thuê chưa `HANDED_OVER`, lô kho chưa có phiếu nhập `POSTED`) và chưa phát sinh thanh toán ròng chưa hoàn/đảo.
- Khi hủy đơn hợp lệ, hệ thống tự động giải phóng lịch giữ xe và tài xế (`RELEASED`) để tái sử dụng cho các đơn khác.
