---
code: SOP-ADM-001
title: Quy trình sự cố hệ thống và khôi phục dữ liệu
version: "1.0"
status: SUPERSEDED
effective_date: 2026-09-01
supersedes: ""
classification: INTERNAL
roles: [ADM, MGR]
srs_refs: [ADM-04, NFR-08, NFR-09]
owner: Process Owner
---

# 1. Phạm vi
Quy trình xử lý sự cố kỹ thuật và khôi phục cơ sở dữ liệu cho phần mềm vận tải - kho vận (phiên bản 1.0 trước khi tích hợp dịch vụ AI Stage 2).

# 2. Tiếp nhận và khắc phục sự cố hệ thống
## 2.1 Khoanh vùng sự cố phần mềm lõi
- Khi phát hiện lỗi dịch vụ hoặc nghi ngờ tài khoản bị truy cập trái phép, `ADM` khóa tài khoản nghi vấn, kiểm tra nhật ký kiểm toán (`audit-logs`) và thông báo `MGR`.

## 2.2 Sao lưu và khôi phục cơ sở dữ liệu
- Thực hiện sao lưu định kỳ cơ sở dữ liệu lõi và khôi phục từ bản sao lưu gần nhất khi xảy ra hỏng dữ liệu.
