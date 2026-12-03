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
