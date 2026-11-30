---
code: POL-COM-002
title: Chính sách phân quyền vai trò (RBAC) và phân tách nhiệm vụ
version: "1.0"
status: ACTIVE
effective_date: 2026-10-01
supersedes: ""
classification: INTERNAL
roles: [SAL, DSP, WHS, FIN, MGR, ADM]
srs_refs: [ADM-01, ADM-02, NFR-02]
owner: Process Owner
---

# 1. Sáu vai trò nghiệp vụ chuẩn trong hệ thống
## 1.1 Ma trận vai trò và phạm vi trách nhiệm
| Mã vai trò | Chức danh | Phạm vi nghiệp vụ chính |
|---|---|---|
| SAL | Nhân viên kinh doanh | Khách hàng, tiếp nhận yêu cầu, báo giá, tạo đơn, đề nghị phụ phí |
| DSP | Điều phối vận hành | Đội xe, tài xế, phân công chuyến, giữ/giao/nhận xe thuê, xử lý sự cố vận tải |
| WHS | Thủ kho | Lô hàng kho, lập và xác nhận phiếu nhập/xuất, đề nghị điều chỉnh tồn |
| FIN | Kế toán / Tài chính | Theo dõi công nợ đơn hàng, ghi nhận thanh toán và đảo bút toán thu |
| MGR | Quản lý nghiệp vụ | Phê duyệt phụ phí, duyệt điều chỉnh kho, hủy đơn, xem báo cáo và audit |
| ADM | Quản trị hệ thống | Tài khoản, vai trò, danh mục dùng chung, nội dung CMS công khai, cấu hình AI |

## 1.2 Nguyên tắc kiểm tra quyền ở backend và hiệu lực tức thì
- Mọi thao tác đọc và ghi dữ liệu đều được kiểm tra quyền tại backend; ẩn nút trên giao diện không thay thế kiểm soát quyền.
- Khi tài khoản bị khóa hoặc bị thu hồi vai trò, phiên đăng nhập và quyền truy cập mất hiệu lực ngay ở yêu cầu kế tiếp.

# 2. Phân tách nhiệm vụ bắt buộc (Separation of Duties)
- Quản trị hệ thống (`ADM`) không trực tiếp thực hiện giao dịch kinh doanh, vận hành chuyến/kho hoặc ghi nhận thanh toán.
- Người đề nghị phụ phí (`SAL`, `DSP`, `WHS`) hoặc người đề nghị điều chỉnh kho (`WHS`) không được tự phê duyệt; quyền phê duyệt thuộc `MGR`.
