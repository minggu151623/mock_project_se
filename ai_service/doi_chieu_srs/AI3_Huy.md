# Huy (AI3, Section 3): đối chiếu với 01_AI_Requirements.pdf

Rà ngày 03/12/2026, trên `main` tại commit `3f575f5`. Cách rà và phần tổng quan ở [README.md](README.md).

## Đã có

| Yêu cầu | Kết quả chạy demo |
|---|---|
| IDP-01 Phân loại và trích xuất | FIN upload được tệp mẫu (`IDP-000002`). Với provider `fake`, kết quả là `UNKNOWN`, đúng như thiết kế |
| IDP-02 Kiểm tra đầy đủ và nhất quán | Trả `PROFILE_NOT_CONFIGURED` vì chưa có template ACTIVE |
| IDP-04 Tóm tắt chứng từ và sự cố | Có API lưu ghi chú nội bộ (`POST /ai/documents/{code}/notes`) |

Muốn demo đọc được chứng từ thật thì cần cấu hình Gemini và template, xem `ai_service/GHI_CHU_SUA_MAA01_AI3.md`.

## Thiếu bên trong yêu cầu bắt buộc

| SRS yêu cầu | Hiện trạng | Gợi ý |
|---|---|---|
| AI-NFR-03: tài liệu dài chạy nền, hiển thị trạng thái, không tạo job trùng | Đã chống trùng bằng `Idempotency-Key` và có trạng thái lần chạy (`/runs`), nhưng `POST /ai/documents/analyze` vẫn chạy đồng bộ trong request | Dùng `ai_service/jobs.py` (đã có `GET /ai/jobs/{code}`) cho PDF nhiều trang |
| Demo đọc được chứng từ | Với provider `fake` luôn trả `UNKNOWN` và `PROFILE_NOT_CONFIGURED` | Thêm `.env.example` gồm `AI_LLM_PROVIDER=gemini` và một `AI_IDP_TEMPLATES_JSON` mẫu, để người chạy thử biết cần cấu hình gì |

## Tập đánh giá

| Yêu cầu | SRS cần | Hiện có | Tình trạng |
|---|---|---|---|
| IDP-01 | ≥ 30 tài liệu mỗi loại; F1 phân loại ≥ 0,95 | `ai_eval/ai3/cases.jsonl`: 210; `visual_corpus/acceptance/cases.jsonl`: 150 | Đạt về tổng số. Cần kiểm lại mỗi loại có đủ 30 không |
| IDP-02 | Có đủ case thiếu trường, sai mã, sai số lượng, file đúng | Chung tập trên | Cần kiểm lại có đủ các nhóm case |
| IDP-04 | ≥ 50 tóm tắt được chấm | `visual_corpus/acceptance/summary_review_cases.jsonl`: 50 | Đạt |

## Mục "nếu còn thời gian" chưa làm

- IDP-03 Đối chiếu bộ chứng từ theo quy trình

## Thay đổi của AI5 dùng tool của Huy

Trên `main` (PR [#15](https://github.com/minggu151623/mock_project_se/pull/15)), WAA-02 (Hỗ trợ sự cố) có thêm bước tóm tắt chứng từ đính kèm. Bước này gọi `tom_tat_chung_tu` trong `ai_service/documents/processing.py`:

```python
documents.tom_tat_chung_tu(
    conn, core=..., gateway=..., user=..., settings=..., now=...,
    document_code="IDP-...",       # hoặc attachment_code="ATT-..."
    incident_description=<mô tả sự cố>,
    record_type="TRIP", record_code=<mã chuyến>,
    external_data_approved=<người dùng đã đồng ý>,
)
```

- WAA-02 đọc `result.code` và trong `extraction`: `document_type`, `summary_points`, `unreadable_fields`, `checks`.
- Hàm ném `AIError` (không tìm thấy tệp, không có quyền, model lỗi…) thì WAA-02 ghi lý do và vẫn trả checklist, biên bản nháp.
- Vai trò của WAA-02 là DSP, MGR; cả hai đều nằm trong vai trò AI3 cho phép.

Nếu Huy đổi chữ ký hàm, các khóa trả về, hoặc giá trị `record_type` được nhận, chạy thêm `pytest ai_service/tests/test_waa02_incident.py`.

## Cập nhật 07/12/2026: đã sửa các mục còn thiếu

| Mục | Đã làm | Kiểm chứng |
|---|---|---|
| AI-NFR-03 tài liệu dài chạy nền | `POST /ai/documents/analyze` nhận `run_mode` (`auto`/`sync`/`background`). `auto`: PDF từ 1 MB (`BACKGROUND_MIN_BYTES`) chạy nền, trả `202` kèm `run` và `status_path`. Xem trạng thái ở `GET /ai/documents/runs/{IDPR-…}` (chỉ người tạo), xong thì trả kèm kết quả. Luồng nền mở kết nối DB riêng; token người dùng chỉ nằm trong bộ nhớ. Không tạo lần chạy trùng: gửi lại cùng khóa trả lại lần đang chạy, khóa khác trả `IDP_RUN_IN_PROGRESS` | 3 test mới trong `test_documents.py`: chạy nền và xem trạng thái, lỗi nền ghi vào lần chạy, tài liệu nhỏ vẫn chạy ngay |
| Giao diện | `DocumentDesk.jsx` hỏi trạng thái mỗi 2 giây khi nhận `202`, hiện "Lần chạy …: RUNNING" tới khi xong | Build `ai_web` qua |
| `.env.example` cho demo | Thêm `ai_service/.env.example`: provider, Gemini key (để trống), tài khoản dịch vụ MAA-02, và `AI_IDP_TEMPLATES_JSON` mẫu cho `DELIVERY_PROOF`, `INVOICE`, `WAREHOUSE_RECEIPT` (ghi rõ là mẫu thử, chưa được Process Owner duyệt) | `test_env_example_templates_are_valid` |
| Kiểm số case IDP-01/02 | Đã đếm: `visual_corpus/acceptance` có đúng 30 tài liệu mỗi loại cho 5 loại; IDP-02 có đủ nhóm thiếu trường (10), sai mã (15), sai số lượng (15), file đúng (90), ảnh kém (20) | — |

Còn để ngỏ: ba loại `QUOTE`, `CUSTOMER_APPROVAL`, `INCIDENT_REPORT` có trong danh sách nhãn mặc định nhưng chưa có tài liệu đánh giá; chờ Process Owner chốt taxonomy (README AI3 ghi đây là "5 nhóm tạm"). IDP-03 vẫn là mục "nếu còn thời gian".
