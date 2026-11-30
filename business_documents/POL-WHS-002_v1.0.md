---
code: POL-WHS-002
title: Chính sách điều chỉnh chứng từ kho và phê duyệt sai lệch (BR-12)
version: "1.0"
status: ACTIVE
effective_date: 2026-10-01
supersedes: ""
classification: INTERNAL
roles: [WHS, MGR]
srs_refs: [WHS-05, BR-12]
owner: Process Owner
---

# 1. Nguyên tắc lập phiếu điều chỉnh tồn kho (BR-12)
## 1.1 Khi nào phải lập phiếu điều chỉnh (DC-)
- Khi phát hiện sai lệch số lượng trên phiếu nhập (`PN-`) hoặc phiếu xuất (`PX-`) đã `POSTED`, tuyệt đối không sửa trực tiếp chứng từ gốc mà phải tạo phiếu điều chỉnh (`DC-`) tham chiếu rõ chứng từ nguồn.
- Phiếu điều chỉnh bắt buộc nêu rõ lý do (`reason`), danh sách dòng cần điều chỉnh với số lượng không vượt quá số lượng của dòng nguồn, và khuyến nghị đính kèm tệp biên bản kiểm kê/bằng chứng.

## 1.2 Kiểm soát tồn âm khi điều chỉnh
- Điều chỉnh giảm phiếu nhập không được làm tồn kho hiện tại của dòng hàng bị âm; nếu hàng đã xuất đi, phải đối soát lại phiếu xuất liên quan trước.

# 2. Thẩm quyền phê duyệt điều chỉnh
- Thủ kho (`WHS`) lập và gửi đề nghị điều chỉnh vào hàng đợi phê duyệt (`/api/warehouse/approvals`).
- Chỉ Quản lý (`MGR`) có quyền phê duyệt (`APPROVE`) hoặc từ chối (`REJECT`, bắt buộc có ghi chú lý do). Tồn kho chỉ thay đổi sau khi `MGR` phê duyệt.
