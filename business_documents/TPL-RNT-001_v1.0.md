---
code: TPL-RNT-001
title: Biên bản bàn giao và nhận lại xe cho thuê
version: "1.0"
status: ACTIVE
effective_date: 2026-10-01
supersedes: ""
classification: INTERNAL
roles: [DSP, SAL, MGR]
srs_refs: [RNT-03, RNT-04]
owner: Process Owner
---

# 1. Mục đích và tình huống áp dụng
- Sử dụng bắt buộc tại hai mốc: bàn giao xe cho khách (`HANDOVER`) và kiểm tra nhận lại xe (`RETURN`) đối với mọi hồ sơ thuê xe (`RNT-`).

# 2. Danh mục kiểm tra bắt buộc trên biên bản
- Thông tin hồ sơ: mã hồ sơ thuê (`RNT-`), mã đơn (`ORD-`), biển số xe, loại xe, thời điểm giao/nhận thực tế.
- Thông tin đối tác: họ tên người nhận xe (lúc giao) hoặc người trả xe (lúc nhận lại).
- Tình trạng kỹ thuật: chỉ số công-tơ-mét (`odometer_km`), tình trạng thân vỏ và kính/lốp (`body_condition`), mức nhiên liệu (`fuel_level`), danh mục giấy tờ và phụ kiện bàn giao (`accessories`).
- Đính kèm ảnh hiện trạng 4 góc xe + đồng hồ km; ghi chú phát sinh (nếu trả muộn ghi nhận `late_minutes`, chuyển đề nghị phụ phí theo `TPL-SAL-002` nếu cần).
