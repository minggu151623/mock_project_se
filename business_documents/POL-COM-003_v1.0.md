---
code: POL-COM-003
title: Chính sách lưu trữ chứng từ bằng chứng và tệp đính kèm
version: "1.0"
status: ACTIVE
effective_date: 2026-10-01
supersedes: ""
classification: INTERNAL
roles: [SAL, DSP, WHS, FIN, MGR, ADM]
srs_refs: [ADM-04, NFR-07]
owner: Process Owner
---

# 1. Quy chuẩn tệp bằng chứng
## 1.1 Định dạng và dung lượng cho phép
- Chỉ chấp nhận ba định dạng chứng từ: `PDF`, `JPG/JPEG` và `PNG`.
- Dung lượng tối đa cho mỗi tệp là `10 MB`; tệp rỗng hoặc vượt ngưỡng bị từ chối ngay khi tải lên.
- Hệ thống kiểm tra chữ ký định dạng (magic bytes) chứ không chỉ dựa vào đuôi tên tệp, và gắn tiêu đề `X-Content-Type-Options: nosniff` khi tải xuống.

## 1.2 Quyền tải lên và tải xuống
- Chỉ vai trò vận hành lập biên bản (`DSP`, `WHS`) được tải tệp bằng chứng lên kho chứng từ gắn với giao nhận chuyến, bàn giao/nhận lại xe thuê hoặc điều chỉnh kho.
- Các vai trò nghiệp vụ (`DSP`, `WHS`, `SAL`, `MGR`, `FIN`) được phép xem và tải tệp phục vụ đối soát và kiểm tra.

# 2. Nguyên tắc lưu trữ và sử dụng trong dịch vụ AI
- Tệp chứng từ đã gắn vào biên bản hoàn thành hoặc phiếu đã chốt không được ghi đè hay xóa bỏ.
- Dịch vụ AI chỉ đọc chứng từ qua API có sẵn bằng phiên người dùng và không tự ý tải lên hay thay đổi chứng từ trên hệ thống lõi.
