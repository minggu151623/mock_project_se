---
code: POL-SAL-001
title: Chính sách quản lý hồ sơ khách hàng, báo giá và chốt đơn dịch vụ
version: "1.0"
status: ACTIVE
effective_date: 2026-10-01
supersedes: ""
classification: INTERNAL
roles: [SAL, MGR]
srs_refs: [SAL-01, SAL-02, SAL-03, SAL-04, SAL-05]
owner: Process Owner
---

# 1. Quản lý khách hàng và cảnh báo trùng lặp
## 1.1 Tạo và duy trì hồ sơ khách hàng
- Hỗ trợ khách hàng cá nhân (`INDIVIDUAL`) và doanh nghiệp (`BUSINESS`) với số điện thoại chuẩn hóa 8–15 chữ số.
- Khi tạo hoặc cập nhật hồ sơ có số điện thoại hoặc email trùng với khách hàng `ACTIVE` khác, hệ thống cảnh báo trùng và yêu cầu `SAL` ghi rõ `duplicate_reason` nếu xác nhận vẫn tạo riêng.
- Khách hàng đã có yêu cầu hoặc đơn liên kết chỉ được ngừng sử dụng (`INACTIVE`), không xóa.

# 2. Lập báo giá, phiên bản và xác nhận đơn
## 2.1 Quy tắc lập và phát hành báo giá
- Báo giá ở trạng thái `DRAFT` được phép chỉnh sửa các dòng phí và điều khoản; chỉ báo giá đã phát hành (`ISSUED`) mới được xuất tệp PDF gửi khách hàng.
- Mỗi báo giá bắt buộc có ngày hiệu lực (`valid_until`); báo giá quá hạn không được dùng để xác nhận tạo đơn.
- Khi điều chỉnh báo giá đã phát hành, phải lập phiên bản mới để bảo toàn lịch sử báo giá đã gửi.

## 2.2 Chuyển đổi báo giá thành đơn dịch vụ
- Một báo giá được khách hàng chấp thuận (`ACCEPTED`) tạo ra duy nhất **một đơn dịch vụ (`ORD-xxxxxx`)**, lưu snapshot giá và nội dung dịch vụ đã chốt.
- Ngay khi xác nhận đơn, hệ thống tự động khởi tạo hồ sơ vận hành tương ứng: chuyến vận tải (`TRP-`) cho `TRANSPORT`, hồ sơ thuê xe (`RNT-`) cho `RENTAL`, hoặc lô hàng (`LOT-`) cho `WAREHOUSE`.
