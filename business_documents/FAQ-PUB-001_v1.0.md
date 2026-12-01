---
code: FAQ-PUB-001
title: Câu hỏi thường gặp về gửi yêu cầu dịch vụ và tra cứu tiến độ trên website
version: "1.0"
status: ACTIVE
effective_date: 2026-10-01
supersedes: ""
classification: PUBLIC
roles: []
srs_refs: [PUB-01, PUB-02, PUB-03, PUB-04]
owner: Process Owner
---

# 1. Gửi yêu cầu dịch vụ trực tuyến
## 1.1 Cần làm gì để gửi yêu cầu thành công?
- Chọn đúng một trong ba biểu mẫu (Vận tải, Thuê xe, Kho), điền đủ thông tin liên hệ và tích chọn xác nhận đã đọc thông tin sử dụng dữ liệu liên hệ.

## 1.2 Tôi có thể gửi nhiều yêu cầu liên tiếp không?
- Hệ thống giới hạn tối đa `5 yêu cầu trong 10 phút` trên mỗi địa chỉ IP để đảm bảo ổn định dịch vụ.

# 2. Tra cứu tiến độ và xử lý khi mất token
## 2.1 Làm sao tra cứu tiến độ đơn hàng hoặc yêu cầu?
- Vào mục Tra cứu tiến độ trên website, nhập mã yêu cầu (`REQ-`) hoặc mã đơn hàng (`ORD-`) kèm token tra cứu được cấp một lần khi gửi. Token luôn được gửi bảo mật qua biểu mẫu `POST`, không nằm trên đường dẫn URL.

## 2.2 Nếu mất token hoặc nhập sai nhiều lần thì sao?
- Nhập sai quá `10 lần trong 15 phút` trên cùng IP sẽ bị tạm khóa tra cứu trong 15 phút. Nếu quên hoặc mất token, hãy liên hệ nhân viên kinh doanh để xác minh và cấp lại token mới.
