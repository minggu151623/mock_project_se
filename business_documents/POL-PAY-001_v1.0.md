---
code: POL-PAY-001
title: Chính sách công nợ đơn hàng, ghi nhận thanh toán và đảo bút toán
version: "1.0"
status: ACTIVE
effective_date: 2026-10-01
supersedes: ""
classification: INTERNAL
roles: [FIN, MGR, SAL]
srs_refs: [SAL-06, PAY-01, PAY-02, PAY-03]
owner: Process Owner
---

# 1. Tính công nợ và hạn thanh toán
## 1.1 Công thức số phải thu và còn lại
- Tổng phải thu của đơn hàng gồm giá trị snapshot đã chốt từ báo giá cộng tổng các khoản phụ phí đã được `MGR` phê duyệt (`APPROVED`).
- Số còn phải thu bằng tổng phải thu trừ tổng các khoản thanh toán hợp lệ (sau khi trừ các bút toán đã đảo).
- `SAL` và `FIN` có quyền điều chỉnh hạn thanh toán (`due_date`) kèm lý do bắt buộc và kiểm tra phiên bản `version`.

# 2. Ghi nhận thanh toán và đảo bút toán
## 2.1 Phương thức thanh toán hợp lệ
- Chỉ Kế toán (`FIN`) có quyền ghi nhận thanh toán cho đơn hàng với hai phương thức: tiền mặt (`CASH`) hoặc chuyển khoản ngân hàng (`BANK_TRANSFER`).
- Số tiền thu mỗi lần phải là số nguyên dương và không vượt số dư còn phải thu của đơn (tránh thu vượt); thời điểm thu thực tế không nằm ở tương lai.

## 2.2 Xử lý sai sót bằng đảo bút toán
- Khoản thanh toán đã ghi nhận không được xóa hoặc sửa số tiền; khi ghi nhầm, `FIN` thực hiện thao tác đảo bút toán (`reverse`) kèm lý do bắt buộc để giữ nguyên vết kiểm toán.
