---
code: POL-PUB-002
title: Chính sách tra cứu tiến độ công khai và giới hạn hiển thị dữ liệu
version: "1.0"
status: ACTIVE
effective_date: 2026-10-01
supersedes: ""
classification: PUBLIC
roles: []
srs_refs: [PUB-04, NFR-03]
owner: Process Owner
---

# 1. Cách thức tra cứu tiến độ an toàn
## 1.1 Kênh và phương thức xác thực tra cứu
- Khách hàng tra cứu tiến độ bằng **mã yêu cầu (`REQ-xxxxxx`) hoặc mã đơn hàng (`ORD-xxxxxx`)** kết hợp với **token tra cứu**.
- Bắt buộc gửi thông tin tra cứu qua phương thức `POST` trong phần thân yêu cầu; nghiêm cấm truyền token trên URL query string.

## 1.2 Bảo vệ chống dò token
- Nếu nhập sai mã hồ sơ hoặc token quá `10 lần thất bại trong vòng 15 phút` trên cùng một địa chỉ IP, hệ thống tạm chặn tra cứu từ IP đó trong cửa sổ 15 phút (trả mã `429`).

# 2. Phạm vi dữ liệu công khai và dữ liệu tuyệt đối ẩn
- **Được hiển thị công khai:** mã hồ sơ, loại dịch vụ, trạng thái hiện tại, danh sách các mốc tiến độ công khai đã đạt và thông tin đầu mối hỗ trợ.
- **Tuyệt đối không hiển thị:** ghi chú trao đổi nội bộ, số dư công nợ, lịch sử thanh toán, lý do nội bộ, thông tin tài xế cá nhân hoặc dữ liệu nhạy cảm của khách hàng khác.
