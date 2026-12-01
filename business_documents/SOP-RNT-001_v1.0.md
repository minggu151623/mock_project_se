---
code: SOP-RNT-001
title: Quy trình giữ xe, bàn giao, nhận lại và hoàn tất hồ sơ thuê xe
version: "1.0"
status: ACTIVE
effective_date: 2026-10-01
supersedes: ""
classification: INTERNAL
roles: [DSP, SAL, MGR]
srs_refs: [RNT-01, RNT-02, RNT-03, RNT-04, RNT-05]
owner: Process Owner
---

# 1. Giữ xe cho hồ sơ thuê (UNASSIGNED → RESERVED)
## 1.1 Chọn xe khả dụng và khóa lịch
- Điều phối (`DSP`) kiểm tra xe khả dụng đúng loại xe trên đơn và tạo đặt giữ xe (`reservation`).
- Trường hợp đổi xe hoặc hủy giữ xe trước bàn giao, bắt buộc nhập cả lý do nội bộ và ghi chú thông báo khách hàng.

# 2. Bàn giao và nhận lại xe (RESERVED → HANDED_OVER → RETURNED)
## 2.1 Lập biên bản bàn giao xe (HANDOVER)
- Lập biên bản theo mẫu `TPL-RNT-001` ghi đủ số km công-tơ-mét, tình trạng thân vỏ, mức nhiên liệu, danh mục phụ kiện, người nhận xe và đính kèm ảnh hiện trạng.

## 2.2 Kiểm tra nhận lại xe và đối chiếu trả muộn (RETURN)
- Kiểm tra lại số km, thân vỏ, nhiên liệu, phụ kiện so với lúc bàn giao; đính kèm ảnh hiện trạng nếu có trầy xước/hư hại.
- Nếu trả muộn (`late_minutes > 0`) hoặc có hư hại cần thu phí phát sinh, ghi chú bổ sung vào hồ sơ thuê và gửi đề nghị phụ phí qua `SAL-08` để `MGR` duyệt (không tự tính phạt).

# 3. Hoàn tất hồ sơ thuê xe (COMPLETED)
- Thực hiện `complete` sau khi xe đã nhận lại đầy đủ và không còn vướng mắc bàn giao để kết thúc vòng đời hồ sơ thuê.
