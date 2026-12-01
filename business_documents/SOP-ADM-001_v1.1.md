---
code: SOP-ADM-001
title: Quy trình sự cố hệ thống, ngắt khẩn cấp AI và khôi phục dữ liệu
version: "1.1"
status: ACTIVE
effective_date: 2026-11-01
supersedes: "1.0"
classification: INTERNAL
roles: [ADM, MGR]
srs_refs: [ADM-04, NFR-08, NFR-09, NFR-11, AI-NFR-02, AI-NFR-05]
owner: Process Owner
---

# 1. Phạm vi
Áp dụng cho cả hệ thống nghiệp vụ Stage 1 và dịch vụ trợ lý AI độc lập Stage 2; thay thế phiên bản `1.0`.

# 2. Xử lý sự cố tài khoản, bảo mật và phần mềm lõi
## 2.1 Ứng phó xâm nhập và khóa tài khoản khẩn cấp
- Khi phát hiện dấu hiệu truy cập trái phép hoặc rò rỉ phiên đăng nhập, `ADM` lập tức khóa tài khoản trên cổng quản trị (thu hồi mọi phiên ngay tức thì) và lập biên bản sự cố theo mẫu `TPL-ADM-001`.
- Rà soát nhật ký kiểm toán chỉ thêm (`audit-logs`) cùng `MGR` để xác định phạm vi ảnh hưởng.

# 3. Ngắt khẩn cấp tính năng AI và rollback phiên bản (Mới ở v1.1)
## 3.1 Kích hoạt Kill Switch dịch vụ AI
- Khi phát hiện tính năng AI trả kết quả sai lệch, có dấu hiệu rò rỉ quyền hoặc bị tấn công prompt injection, `ADM` tắt ngay tính năng đó qua `PUT /api/ai/admin/features/{name}` (kèm lý do bắt buộc).
- Người dùng chuyển sang thao tác thủ công trên cổng nội bộ Stage 1 không bị gián đoạn (AI-NFR-02).

## 3.2 Rollback phiên bản Prompt hoặc Index tri thức
- Sử dụng `POST /ai/admin/features/{name}/versions/{kind}/{version}/activate` để quay ngay về phiên bản `PROMPT` hoặc `INDEX` ổn định trước đó.
- Phiên bản mới chỉ được mở lại sau khi vượt qua toàn bộ bộ đánh giá offline và bộ kiểm thử bảo mật chéo.

# 4. Sao lưu và kiểm diễn tập khôi phục
- Sao lưu tách biệt cơ sở dữ liệu lõi và `ai.db` cùng snapshot chỉ mục; ghi nhận kết quả diễn tập khôi phục định kỳ và báo cáo `MGR`.
