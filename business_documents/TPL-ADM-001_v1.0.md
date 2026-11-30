---
code: TPL-ADM-001
title: Biểu mẫu cấp/thu hồi tài khoản, báo cáo sự cố bảo mật và thay đổi cấu hình AI
version: "1.0"
status: ACTIVE
effective_date: 2026-10-01
supersedes: ""
classification: INTERNAL
roles: [ADM, MGR]
srs_refs: [ADM-01, ADM-02, ADM-04, AI-NFR-05]
owner: Process Owner
---

# 1. Mục đích và tình huống áp dụng
- Sử dụng khi Quản trị viên (`ADM`) hoặc Quản lý (`MGR`) đề nghị tạo mới tài khoản, thay đổi vai trò RBAC, khóa tài khoản khẩn cấp, ghi nhận sự cố bảo mật/prompt injection hoặc kích hoạt/tắt/rollback phiên bản dịch vụ AI.

# 2. Thông tin bắt buộc
- Loại yêu cầu: Cấp/đổi quyền tài khoản, Khóa tài khoản, Sự cố bảo mật, hoặc Bật/tắt/Rollback tính năng AI.
- Đối tượng tác động (tên đăng nhập, vai trò, hoặc tên tính năng AI và mã phiên bản `PROMPT`/`INDEX`).
- Lý do thực hiện, kết quả kiểm tra eval/audit liên quan, người thực hiện (`ADM`) và người xác nhận (`MGR`).
