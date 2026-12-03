# Business_Documents

Thư mục chứa tài liệu nghiệp vụ (policy, SOP, biểu mẫu, FAQ, hồ sơ công ty) cho trợ lý tri thức ở Section 2 và cho các Agent ở Section 5. Hiện có đủ 33 mã tài liệu, một số mã có nhiều phiên bản. Đây là bản nhóm tự soạn từ SRS để dựng và kiểm thử, chưa được Process Owner duyệt; khi có bản chính thức thì thay vào, giữ nguyên khuôn bên dưới.

Đây chỉ là dữ liệu cho dịch vụ AI đọc. Phần mềm Stage 1 không đọc thư mục này, và thêm tài liệu vào đây không làm thay đổi phần mềm.

## Danh sách tài liệu cần có

SRS nhắc tới 33 mã tài liệu (mục 8 của `00_Overall_SRS.pdf` và bảng "Tài liệu nghiệp vụ áp dụng" ở cuối từng file SRS):

| Loại | Mã |
|---|---|
| Hồ sơ công ty | ORG-COM-001 |
| Policy | POL-COM-001, POL-COM-002, POL-COM-003, POL-PUB-001, POL-PUB-002, POL-SAL-001, POL-SAL-002, POL-TRN-001, POL-RNT-001, POL-WHS-001, POL-WHS-002, POL-PAY-001, POL-ADM-001, POL-ADM-002 |
| SOP | SOP-SAL-001, SOP-TRN-001, SOP-RNT-001, SOP-WHS-001, SOP-PAY-001, SOP-ADM-001 |
| Biểu mẫu | TPL-SAL-001, TPL-SAL-002, TPL-TRN-001, TPL-RNT-001, TPL-WHS-001, TPL-PAY-001, TPL-ADM-001 |
| FAQ | FAQ-PUB-001, FAQ-TRN-001, FAQ-RNT-001, FAQ-WHS-001, FAQ-PAY-001 |

Nội dung website không cần đặt ở đây: Section 2 đọc qua `GET /api/public/contents`.

## Khuôn mỗi tài liệu

Mỗi phiên bản là một file Markdown, tên `<mã>_v<phiên bản>.md`, ví dụ `SOP-ADM-001_v1.1.md`. Phiên bản cũ giữ nguyên, không ghi đè.

```markdown
---
code: SOP-ADM-001
title: Quy trình sự cố và khôi phục
version: "1.1"
status: ACTIVE            # ACTIVE | SUPERSEDED | DRAFT
effective_date: 2026-11-01
supersedes: "1.0"         # bỏ trống nếu là bản đầu
classification: INTERNAL  # PUBLIC | INTERNAL
roles: [ADM, MGR]         # vai trò được đọc; PUBLIC thì để []
srs_refs: [ADM-04, NFR-08, NFR-09, NFR-11]
owner: Process Owner
---

# 1. Phạm vi
...
```

Quy tắc:
- Mỗi kết luận nghiệp vụ nằm dưới một heading có số mục, để trích dẫn được tới mã, phiên bản và mục.
- Giá trị lấy từ SRS. Không đưa số tiền, tồn hay lịch hiện thời vào tài liệu: các số này luôn lấy từ phần mềm qua API.
- Cần ít nhất một tài liệu có hai phiên bản (một ACTIVE, một SUPERSEDED), để kiểm OKA-02 và OKA-03.
