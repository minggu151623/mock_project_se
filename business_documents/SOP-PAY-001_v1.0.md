---
code: SOP-PAY-001
title: Quy trình theo dõi công nợ, thu tiền và đối soát cuối ngày
version: "1.0"
status: ACTIVE
effective_date: 2026-10-01
supersedes: ""
classification: INTERNAL
roles: [FIN, MGR]
srs_refs: [PAY-01, PAY-02, PAY-03, ADM-05]
owner: Process Owner
---

# 1. Theo dõi công nợ và nhắc hạn thanh toán
## 1.1 Rà soát danh sách đơn chưa thanh toán và quá hạn
- Hàng ngày `FIN` kiểm tra danh sách đơn có trạng thái `UNPAID`, `PARTIAL` hoặc `OVERDUE` trên cổng công nợ.
- Khi có thỏa thuận gia hạn với khách hàng, `FIN` hoặc `SAL` cập nhật hạn thanh toán (`due_date`) kèm lý do rõ ràng.

# 2. Ghi nhận thu tiền và xử lý sai sót
## 2.1 Lập phiếu thu và ghi nhận hệ thống
- Kiểm tra chứng từ chuyển khoản hoặc phiếu thu tiền mặt theo mẫu `TPL-PAY-001`, ghi nhận thanh toán với đúng phương thức (`CASH`/`BANK_TRANSFER`), số tiền, thời điểm thực tế và mã tham chiếu giao dịch ngân hàng.

## 2.2 Đảo bút toán khi ghi nhận nhầm
- Nếu phát hiện nhập sai số tiền hoặc nhầm đơn hàng, `FIN` thực hiện đảo bút toán (`reverse`) kèm lý do cụ thể rồi ghi nhận lại bút toán đúng; đối chiếu lại số dư phải thu trước khi chốt ca.
