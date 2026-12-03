---
code: POL-COM-001
title: Chính sách mã định danh hồ sơ, múi giờ và toàn vẹn giao dịch
version: "1.0"
status: ACTIVE
effective_date: 2026-10-01
supersedes: ""
classification: INTERNAL
roles: [SAL, DSP, WHS, FIN, MGR, ADM]
srs_refs: [BR-01, BR-02, NFR-01, NFR-06]
owner: Process Owner
---

# 1. Quy tắc mã định danh và múi giờ hệ thống
## 1.1 Định dạng mã hồ sơ chuẩn
| Tiền tố | Đối tượng nghiệp vụ | Quy tắc |
|---|---|---|
| REQ- | Yêu cầu dịch vụ | Duy nhất, cấp tự động tăng dần |
| QUO- | Báo giá | Gắn với mã yêu cầu và số phiên bản |
| ORD- | Đơn dịch vụ | Một báo giá chấp thuận chỉ sinh một đơn |
| TRP- | Chuyến vận tải | Khởi tạo từ đơn dịch vụ TRANSPORT |
| RNT- | Hồ sơ thuê xe | Khởi tạo từ đơn dịch vụ RENTAL |
| LOT- | Lô hàng kho | Khởi tạo từ đơn dịch vụ WAREHOUSE |
| PN- / PX- / DC- | Phiếu nhập / xuất / điều chỉnh kho | Chứng từ POSTED bất biến |

## 1.2 Múi giờ và thời điểm thực tế
- Hệ thống thống nhất hiển thị và tính ngày nghiệp vụ theo múi giờ Việt Nam (`Asia/Ho_Chi_Minh`, UTC+7).
- Thời điểm thực tế ghi nhận trên mốc vận tải, biên bản thuê xe hoặc phiếu kho không được lớn hơn thời điểm hiện tại và không được sớm hơn mốc thực tế liền trước.

# 2. Chống gửi lặp, khóa lạc quan và cấm xóa giao dịch
## 2.1 Chống gửi lặp và kiểm soát cập nhật cạnh tranh
- Các thao tác tạo hoặc xác nhận giao dịch trọng yếu sử dụng `Idempotency-Key` để chống tạo bản ghi trùng khi mất mạng hoặc bấm lặp.
- Mọi cập nhật trạng thái hồ sơ đều kiểm tra `version` (optimistic locking); khi phát hiện sai lệch phiên bản, nhân viên bắt buộc tải lại dữ liệu mới nhất trước khi tiếp tục.

## 2.2 Nguyên tắc không xóa dữ liệu đã phát sinh giao dịch
- Dữ liệu khách hàng, xe, tài xế, danh mục, chứng từ đã tham gia giao dịch không được xóa vật lý; chỉ chuyển trạng thái ngừng sử dụng (`INACTIVE`) hoặc lập chứng từ điều chỉnh/đảo bút toán theo quy trình.
