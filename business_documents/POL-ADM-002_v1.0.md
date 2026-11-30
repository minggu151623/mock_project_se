---
code: POL-ADM-002
title: Chính sách nhật ký kiểm toán (Audit Log), sao lưu và quản trị tính năng AI
version: "1.0"
status: ACTIVE
effective_date: 2026-10-01
supersedes: ""
classification: INTERNAL
roles: [ADM, MGR]
srs_refs: [ADM-04, NFR-08, NFR-09, AI-NFR-01, AI-NFR-05]
owner: Process Owner
---

# 1. Nhật ký kiểm toán chỉ thêm (Append-Only Audit Log)
## 1.1 Tính bất biến của nhật ký kiểm toán
- Mọi thao tác quản trị, thay đổi trạng thái nghiệp vụ, phê duyệt, xuất báo cáo và bật/tắt AI đều ghi nhật ký kiểm toán với người thực hiện, thời điểm, đối tượng, dữ liệu trước/sau và lý do.
- Bảng nhật ký kiểm toán áp dụng cơ chế chỉ thêm (`append-only`), cấm mọi lệnh `UPDATE` và `DELETE` ở cấp cơ sở dữ liệu.
- Quyền tra cứu nhật ký kiểm toán thuộc về `ADM` và `MGR`.

# 2. Quản trị an toàn dịch vụ AI
## 2.1 Kill switch, phiên bản và che dữ liệu cá nhân
- `ADM` có quyền bật/tắt khẩn cấp từng tính năng AI kèm lý do; khi tính năng bị tắt, hệ thống trả fallback hướng dẫn thao tác thủ công và không ảnh hưởng quy trình Stage 1.
- Mọi phiên bản `PROMPT`, `MODEL`, `INDEX` phải đăng ký trong `component_versions`; chỉ mục tri thức mới chỉ được kích hoạt sau khi vượt qua bộ đánh giá offline và luôn cho phép rollback về bản trước.
- Dữ liệu cá nhân (SĐT, email, CCCD/CMND) được che trước khi gửi tới mô hình ngôn ngữ bên ngoài; không lưu token phiên hay API key vào log hoặc kho mã nguồn.
