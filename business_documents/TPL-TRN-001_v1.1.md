---
code: TPL-TRN-001
title: Biên bản giao nhận hàng hóa và báo cáo sự cố vận tải
version: "1.1"
status: ACTIVE
effective_date: 2026-11-01
supersedes: "1.0"
classification: INTERNAL
roles: [DSP, SAL, MGR]
srs_refs: [TRN-03, TRN-04, TRN-05]
owner: Process Owner
---

# 1. Mục đích và tình huống áp dụng
- Sử dụng khi điều phối (`DSP`) và tài xế lập biên bản nhận hàng, giao hàng (POD) hoặc lập biên bản sự cố trên đường (trễ giờ, hỏng xe, hư hại/mất hàng, giao hàng không thành công) cho chuyến vận tải (`TRP-`).

# 2. Cấu trúc trường bắt buộc (Phiên bản 1.1)
| Phần | Trường thông tin bắt buộc |
|---|---|
| 1. Thông tin chuyến | Mã chuyến (`TRP-`), mã đơn (`ORD-`), biển số xe, tài xế, thời điểm thực tế |
| 2. Bàn giao / Giao nhận | Người giao/người nhận, tình trạng bao bì/hàng hóa, khối lượng thực tế, ghi chú chênh lệch |
| 3. Ghi nhận sự cố (nếu có) | Loại sự cố (`DELAY`/`BREAKDOWN`/`DAMAGE`/`DELIVERY_FAILED`/`OTHER`), mô tả hiện trường, người xử lý, giờ dự kiến khắc phục |
| 4. Phân cấp & Bằng chứng | Cờ báo cáo `MGR` (bắt buộc nếu hư hỏng/mất hàng/an toàn), mã ảnh chụp bằng chứng đính kèm |
