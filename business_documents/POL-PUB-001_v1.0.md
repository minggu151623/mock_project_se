---
code: POL-PUB-001
title: Chính sách bảo vệ thông tin liên hệ và tiếp nhận yêu cầu công khai
version: "1.0"
status: ACTIVE
effective_date: 2026-10-01
supersedes: ""
classification: PUBLIC
roles: []
srs_refs: [PUB-02, PUB-03, NFR-03, NFR-12]
owner: Process Owner
---

# 1. Quy định thu thập và xác nhận sử dụng dữ liệu liên hệ
## 1.1 Điều kiện bắt buộc khi gửi yêu cầu trên website
- Khách hàng khi gửi biểu mẫu vận tải, thuê xe hoặc kho phải cung cấp đủ thông tin liên hệ hợp lệ (họ tên, số điện thoại 8–15 chữ số) và chi tiết tối thiểu theo loại dịch vụ.
- Bắt buộc xác nhận đã đọc thông tin sử dụng dữ liệu liên hệ (`data_use_acknowledged = true`); yêu cầu thiếu xác nhận bị hệ thống từ chối.

## 1.2 Giới hạn tần suất gửi yêu cầu công khai
- Để chống spam, mỗi địa chỉ IP chỉ được gửi tối đa `5 yêu cầu trong vòng 10 phút`. Khi vượt ngưỡng, hệ thống trả mã lỗi `429` và yêu cầu thử lại sau.

# 2. Cấp mã hồ sơ và bảo mật token tra cứu
- Mỗi yêu cầu hợp lệ được cấp một mã yêu cầu duy nhất (`REQ-xxxxxx`) và một token tra cứu ngẫu nhiên tối thiểu `128 bit`.
- Token tra cứu chỉ hiển thị đúng một lần ở phản hồi gửi đầu tiên; hệ thống chỉ lưu giá trị băm `SHA-256` của token và không lưu dạng chữ rõ trong cơ sở dữ liệu hay bảng chống gửi lặp.
- Nếu khách hàng làm mất token, liên hệ bộ phận Kinh doanh (`SAL`) để xác minh danh tính và thực hiện cấp lại token mới (vô hiệu hóa token cũ).
