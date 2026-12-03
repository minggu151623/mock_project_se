# Quang (AI1, Section 1): đối chiếu với 01_AI_Requirements.pdf

Rà ngày 03/12/2026, trên `main` tại commit `3f575f5`. Cách rà và phần tổng quan ở [README.md](README.md).

## Đã có

| Yêu cầu | Kết quả chạy demo |
|---|---|
| SRI-01, 03, 04, 05 (`ai_service/intake.py`) | SAL phân tích được yêu cầu: có loại dịch vụ, ý định, mức ưu tiên và danh sách trường còn thiếu. DSP gọi thì bị chặn (`403`) |

Không thấy thiếu ý chức năng nào so với SRS.

**Lưu ý khi chuyển sang Gemini:** với provider `fake`, câu "Cần xe 5 tấn chở 3 tấn hàng từ kho Bình Dương về Q7" bị xếp vào dịch vụ `WAREHOUSE`, vì baseline chỉ bắt từ khóa "kho". Đây là giới hạn của bản giả, nhưng nên đưa case này vào tập đánh giá.

## Tập đánh giá: phần thiếu chính

`ai_service/GAPS.md` đã ghi rằng hiện chỉ có test smoke/regression, chưa có tập nghiệm thu.

| Yêu cầu | SRS cần | Hiện có | Tình trạng |
|---|---|---|---|
| SRI-01 | ≥ 100 yêu cầu đại diện; 100% không sai trường định danh/số lượng; ≥ 90% bản chuẩn hóa được SAL chấp nhận | `ai_eval/ai1/sri03_smoke.jsonl`: 12 case | **Thiếu** |
| SRI-03 | Tập test riêng chưa dùng khi phát triển; Macro F1 ≥ 0,85; confusion matrix | 12 case smoke | **Thiếu** |
| SRI-04 | Precision/recall theo từng trường; F1 ≥ 0,90 cho điện thoại, ngày giờ, khối lượng | Chưa có tập riêng | **Thiếu** |
| SRI-05 | ≥ 50 case; 95% câu hỏi bao phủ trường thiếu; SAL chấm ≥ 4/5 | Chưa có | **Thiếu** |

## Mục "nếu còn thời gian" chưa làm

- **SRI-02 Phát hiện yêu cầu trùng.** Chưa có. Core không phát sự kiện khi có yêu cầu mới (`GAPS.md` #3), nên chỉ chạy được khi người dùng mở hồ sơ, hoặc bằng job quét định kỳ.
- **WAA-01 Agent hoàn thiện yêu cầu** (làm cùng Minh). `intake.py` đã có phần lớn chuỗi: chuẩn hóa → phân loại → trích xuất → trường bắt buộc → câu hỏi/tóm tắt → SAL review. Nhưng chuỗi này chạy như hàm cố định, chưa qua `agent/runtime.py`, và còn thiếu bước kiểm tra trùng (SRI-02) và bước tra policy/SOP.

## WAA-01: đề xuất của Minh, cần Quang trả lời

Minh đã làm xong WAA-02, 03, 04, 05 và muốn làm tiếp WAA-01. Vì WAA-01 dùng lại chuỗi trong `intake.py`, Minh cần Quang đồng ý trước. Đề xuất:

- **Không viết lại `intake.py`.** Minh tạo module mới `ai_service/waa/request_completion.py`, chạy qua `AgentRunner` như WAA-02/03. Mỗi bước là một tool gọi lại hàm có sẵn của `intake.py`:
  - chuẩn hóa, phân loại, trích xuất;
  - kiểm trường bắt buộc;
  - soạn câu hỏi làm rõ và tóm tắt.
- **Thêm hai tool mới:**
  - kiểm tra trùng: đọc `/api/sales/requests` bằng token người dùng, so số điện thoại, loại dịch vụ và ngày. Đây là bản đơn giản của SRI-02, chạy khi SAL mở yêu cầu;
  - tra chính sách: `SOP-SAL-001`, `POL-SAL-001` qua `find_document`.
- **Dừng ở `NEED_USER`** để SAL duyệt, giống luồng hiện tại. Agent không ghi vào core.
- **Phần phải đụng `intake.py`:**
  - hiện `analyze()` gộp cả chuỗi trong một hàm, khoảng 190 dòng;
  - hầu hết hàm phụ là hàm riêng, tên bắt đầu bằng `_`.

  Muốn mỗi bước là một tool thì cần tách `analyze()` thành các hàm con (chuẩn hóa, phân loại và trích xuất, kiểm trường, soạn câu hỏi) và cho module khác gọi được. `analyze()` vẫn giữ nguyên đầu vào, đầu ra, và test hiện có của AI1 phải qua. Minh sẽ ghi rõ từng chỗ trong PR để Quang review.

Quang chọn một trong ba:
1. Đồng ý, Minh làm theo đề xuất trên;
2. Quang tự làm WAA-01;
3. Bỏ WAA-01 và ghi lý do vào `ai_service/GAPS.md`.
