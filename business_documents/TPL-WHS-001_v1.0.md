---
code: TPL-WHS-001
title: Phiếu nhập kho, xuất kho và biên bản đề nghị điều chỉnh tồn kho
version: "1.0"
status: ACTIVE
effective_date: 2026-10-01
supersedes: ""
classification: INTERNAL
roles: [WHS, MGR]
srs_refs: [WHS-02, WHS-03, WHS-05]
owner: Process Owner
---

# 1. Mục đích và tình huống áp dụng
- Sử dụng cho thủ kho (`WHS`) khi lập phiếu nhập kho (`PN-`), phiếu xuất kho (`PX-`) hoặc biên bản đề nghị điều chỉnh tồn kho (`DC-`) trình Quản lý (`MGR`) duyệt trên các lô hàng (`LOT-`).

# 2. Thông tin bắt buộc theo từng loại phiếu
| Loại phiếu | Thông tin bắt buộc |
|---|---|
| Phiếu nhập (`PN-`) | Mã lô (`LOT-`), thời điểm nhập thực tế, người giao hàng, tình trạng hàng, lý do chênh lệch (nếu có), bảng mã hàng – đơn vị – số lượng thực nhận |
| Phiếu xuất (`PX-`) | Mã lô (`LOT-`), thời điểm xuất thực tế, người nhận hàng, điểm đến (`destination`), mã chuyến vận tải liên kết (nếu có), bảng mã hàng – đơn vị – số lượng xuất |
| Phiếu điều chỉnh (`DC-`) | Mã chứng từ nguồn (`PN-`/`PX-`), lý do sai lệch bắt buộc, số lượng điều chỉnh không vượt chứng từ nguồn, tệp biên bản kiểm kê đính kèm |
