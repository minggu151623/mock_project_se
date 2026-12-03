---
code: SOP-WHS-001
title: Quy trình nhập kho, xuất kho, điều chỉnh tồn và đóng lô hàng
version: "1.0"
status: ACTIVE
effective_date: 2026-10-01
supersedes: ""
classification: INTERNAL
roles: [WHS, MGR]
srs_refs: [WHS-01, WHS-02, WHS-03, WHS-04, WHS-05, WHS-06]
owner: Process Owner
---

# 1. Khai báo dòng hàng và nhập kho (WAITING_RECEIPT → IN_STORAGE)
## 1.1 Khai báo danh mục hàng của lô
- Thủ kho (`WHS`) kiểm tra lô hàng ở trạng thái `WAITING_RECEIPT`, khai báo các dòng hàng (`lot_lines`) với mã hàng, tên hàng, đơn vị đếm cố định (`unit_code`) và số lượng dự kiến.

## 1.2 Lập và xác nhận phiếu nhập kho (PN-)
- Tạo phiếu nhập nháp (`DRAFT`) theo mẫu `TPL-WHS-001`, ghi thời điểm thực tế, người giao, tình trạng hàng và lý do chênh lệch (nếu thực nhận khác dự kiến).
- Kiểm đếm xong mới bấm xác nhận (`POSTED`); ngay khi phiếu nhập đầu tiên được `POSTED`, lô tự chuyển sang `IN_STORAGE` và cộng tồn kho.

# 2. Xuất kho và xử lý điều chỉnh sai lệch
## 2.1 Lập và xác nhận phiếu xuất kho (PX-)
- Tạo phiếu xuất nháp (`DRAFT`) ghi người nhận, điểm đến và mã chuyến vận tải liên kết (nếu có); lưu ý phiếu nháp chưa trừ tồn.
- Bấm xác nhận (`POSTED`) để hệ thống kiểm tra tồn thực tế và trừ tồn an toàn.

## 2.2 Xử lý sai lệch trên phiếu đã POSTED
- Lập phiếu điều chỉnh (`DC-`) gắn với chứng từ nguồn và lý do rõ ràng, chuyển `MGR` phê duyệt trong hàng đợi `/api/warehouse/approvals`.

# 3. Đóng lô hoàn tất (COMPLETED)
- Xác nhận tồn toàn bộ dòng bằng `0`, không còn phiếu nháp/điều chỉnh chờ duyệt hoặc phụ phí chờ duyệt, sau đó thực hiện đóng lô với cờ `no_more_receipts = true`.
