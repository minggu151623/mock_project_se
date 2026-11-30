---
code: POL-WHS-001
title: Chính sách quản lý lô hàng kho, đơn vị tính và nguyên tắc tồn kho (BR-10, BR-11)
version: "1.0"
status: ACTIVE
effective_date: 2026-10-01
supersedes: ""
classification: INTERNAL
roles: [WHS, MGR, SAL, DSP]
srs_refs: [WHS-01, WHS-02, WHS-03, WHS-04, BR-10, BR-11]
owner: Process Owner
---

# 1. Nguyên tắc đơn vị tính và sổ cái tồn kho
## 1.1 Tách biệt đơn vị hàng hóa (BR-10)
- Mỗi dòng hàng trong lô (`lot_lines`) gắn cố định một đơn vị đếm chuẩn (ví dụ: kiện, thùng, pallet) với số lượng nguyên dương.
- Tuyệt đối không cộng gộp số lượng giữa các đơn vị khác nhau; báo cáo tổng hợp tồn luôn nhóm theo từng `unit_code`.

## 1.2 Quy tắc tính tồn và chống tồn âm (BR-11)
- Tồn kho thực tế (`on_hand`) được tính duy nhất từ các chứng từ đã xác nhận (`POSTED`): tổng nhập trừ tổng xuất, cộng/trừ các phiếu điều chỉnh đã duyệt.
- Phiếu nháp (`DRAFT`) không làm thay đổi tồn kho và không giữ chỗ hàng; tồn kho luôn được kiểm tra lại tại thời điểm bấm xác nhận (`POSTED`) để chống tồn âm ngay cả khi có nhiều thao tác đồng thời.
- Chứng từ đã ở trạng thái `POSTED` là bất biến, không được sửa hoặc xóa.

# 2. Tuổi lưu kho và đóng lô hàng
## 2.1 Ý nghĩa tuổi lô lưu kho
- Tuổi lưu kho (`storage_age_days`) tính theo số ngày lịch kể từ lần nhập kho đầu tiên của lô đang `IN_STORAGE`. Đây không phải tuổi từng kiện riêng lẻ và không dùng để tự động tính phí lưu kho.

## 2.2 Điều kiện đóng lô hoàn tất (COMPLETED)
- Lô chỉ được đóng sang `COMPLETED` khi tồn kho tất cả dòng hàng bằng `0`, không còn phiếu nháp (`DRAFT`) hay đề nghị điều chỉnh chờ duyệt, không còn phụ phí chờ duyệt trên đơn liên quan, và thủ kho xác nhận `no_more_receipts = true`.
- Lô đã `COMPLETED` hoặc `CANCELLED` không nhận thêm chứng từ; nhu cầu lưu kho mới phải tạo đơn dịch vụ mới.
