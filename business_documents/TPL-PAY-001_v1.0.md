---
code: TPL-PAY-001
title: Phiếu xác nhận thanh toán, đối chiếu công nợ và yêu cầu đảo bút toán
version: "1.0"
status: ACTIVE
effective_date: 2026-10-01
supersedes: ""
classification: INTERNAL
roles: [FIN, MGR, SAL]
srs_refs: [PAY-01, PAY-02, PAY-03]
owner: Process Owner
---

# 1. Mục đích và tình huống áp dụng
- Sử dụng khi Kế toán (`FIN`) xác nhận thu tiền khách hàng (`CASH` hoặc `BANK_TRANSFER`), gửi bảng đối chiếu công nợ định kỳ hoặc lập phiếu yêu cầu đảo bút toán thu ghi nhầm.

# 2. Các trường thông tin bắt buộc
- Mã đơn dịch vụ (`ORD-`), mã khách hàng (`CUS-`), số tiền thanh toán (VND), thời điểm phát sinh thực tế.
- Phương thức thanh toán (`CASH` / `BANK_TRANSFER`), mã tham chiếu chứng từ ngân hàng (bắt buộc với chuyển khoản), ghi chú đối soát.
- Trường hợp đảo bút toán: mã giao dịch thu gốc, lý do đảo bút toán rõ ràng và xác nhận của kế toán thực hiện.
