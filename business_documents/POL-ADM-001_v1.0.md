---
code: POL-ADM-001
title: Chính sách quản trị tài khoản, mật khẩu, phiên đăng nhập và quản trị nội dung CMS
version: "1.0"
status: ACTIVE
effective_date: 2026-10-01
supersedes: ""
classification: INTERNAL
roles: [ADM, MGR]
srs_refs: [ADM-01, ADM-02, ADM-03, PUB-05, NFR-02]
owner: Process Owner
---

# 1. Quản trị vòng đời tài khoản và phiên đăng nhập
## 1.1 Quy tắc tạo tài khoản, khóa và đặt lại mật khẩu
- Chỉ `ADM` được tạo tài khoản mới, gán/thu hồi vai trò, khóa/mở khóa tài khoản và đặt lại mật khẩu tạm thời (`must_change_password = true`).
- Tài khoản ở trạng thái `must_change_password` bắt buộc đổi mật khẩu trước khi gọi các nghiệp vụ khác hoặc dùng dịch vụ AI.
- Thông báo đăng nhập thất bại phải đồng nhất, tuyệt đối không tiết lộ tên đăng nhập có tồn tại hay không.

## 1.2 Thời hạn phiên đăng nhập
- Token phiên đăng nhập dài tối thiểu `128 bit`, lưu dạng băm `SHA-256` trong bảng `user_sessions`.
- Phiên tự động hết hạn sau `30 phút không hoạt động` (`SESSION_IDLE_TIMEOUT`), và bị thu hồi ngay lập tức khi người dùng đăng xuất hoặc tài khoản bị khóa.

# 2. Quản trị danh mục dùng chung và nội dung website công khai (CMS)
- Chỉ `ADM` được thêm/sửa/ngừng sử dụng danh mục loại xe, đơn vị hàng hóa, danh mục dịch vụ và biên tập xuất bản nội dung CMS (`PUB-05`).
- Danh mục đã được sử dụng trong giao dịch không được xóa vật lý mà chỉ chuyển trạng thái ngừng áp dụng.
