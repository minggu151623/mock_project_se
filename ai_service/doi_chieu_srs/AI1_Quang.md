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
  - WAA-01 đã có bản đơn giản: tool `find_similar_requests` trong `ai_service/waa/request_completion.py` tìm yêu cầu NEW/CLARIFYING/QUOTING cùng số điện thoại, email hoặc mã khách hàng.
  - SRI-02 có thể dùng lại phần đọc và so khớp này rồi thêm điểm tương đồng nội dung. SRS còn đòi precision ≥ 0,90 trên cặp trùng đã gắn nhãn.

## Thay đổi của AI5 ảnh hưởng tới Quang

Minh đã làm WAA-01 (Agent hoàn thiện yêu cầu), đã merge vào `main` qua PR [#15](https://github.com/minggu151623/mock_project_se/pull/15). WAA-01 dùng lại chuỗi của `intake.py`, nên Minh đã sửa file này.

**`intake.py`: tách `analyze()` thành các hàm bước.** Đầu vào, đầu ra của `analyze()` không đổi. Toàn bộ test của AI1 vẫn qua.

| Hàm mới | Việc |
|---|---|
| `validate_input(message, contact)` | Kiểm độ dài và kiểu dữ liệu đầu vào |
| `load_request(core, user, request_code)` | Đọc yêu cầu có sẵn bằng token người dùng |
| `call_model(conn, *, gateway, user, message, current, now, feature=FEATURE)` | Gọi model qua gateway, trả `(IntakeOutput, versions)` |
| `validate_output(message, output, current, now)` | Kiểm kết quả model: đoạn nguồn, trường sai, trường thiếu, xung đột, mức ưu tiên |
| `prepare_review(output, checked, request_code)` | Dựng bản cho SAL review: câu hỏi, tóm tắt bàn giao |
| `private_values_of`, `redact_for_storage` | Che nội dung khách và số liên hệ trước khi lưu |
| `save_review(conn, *, ..., feature=FEATURE, subject_ref=None)` | Lưu `ai_result` và tạo `pending_action` |
| `request_info(current)` | Thông tin yêu cầu trả về cho màn hình |

`analyze()` giờ chỉ gọi lần lượt các hàm trên.

**WAA-01 gọi các tên sau của `intake.py`.** Đổi tên hay đổi chữ ký thì báo Minh, hoặc chạy `pytest ai_service/tests/test_waa01_*` trước khi push:
- các hàm bước: `validate_input`, `call_model`, `validate_output`, `prepare_review`, `save_review`, `request_info`;
- hàm và hằng khác: `required_missing`, `REQUIRED_FIELDS`, `SERVICE_TYPE_LABELS`, `ExtractedValue`, `fake_handler`;
- hàm riêng (tên bắt đầu bằng `_`): `_redact_pii_for_storage`, `_extract_contact_evidence`, `_valid_service_value`. Nếu Quang muốn, có thể bỏ dấu `_` để thành hàm công khai.

**WAA-01 thêm gì so với chuỗi của AI1:**
- chạy qua `agent/runtime.py`, mỗi bước là một tool có trace;
- kiểm tra yêu cầu tương tự trước khi phân tích, có thì dừng cho SAL xem;
- tra SOP-SAL-001 và POL-SAL-001 bằng tool `tra_cuu_quy_dinh` của Vũ;
- lưu bằng tool `save_draft` (`PROPOSE_WRITE`), dùng đúng hai API ghi của AI1 trong `WRITE_ALLOWLIST`.

WAA-01 có feature riêng (`waa01_request_completion`), nên kết quả và số liệu của nó không lẫn vào `ai1_customer_intake`.

**Quang cần làm:** review phần `intake.py` đã merge ở PR #15. Không có việc bắt buộc nào khác do thay đổi này.

## Cập nhật 07/12/2026: bộ nghiệm thu dự thảo

Đã thêm vào `main`:
- `ai_eval/ai1/sri_acceptance.jsonl`: 100 yêu cầu có nhãn (loại dịch vụ, ý định, từng trường, liên hệ, trường thiếu), trong đó 63 case thiếu trường cho SRI-05. Sinh bằng `ai_eval/ai1/generate_acceptance.py`, seed cố định;
- `ai_eval/ai1/eval_acceptance.py`: chấm đúng chuỗi `call_model` → `validate_output` → `prepare_review` theo chỉ số SRS: SRI-01 (giá trị định danh/số lượng sai, giữ đủ con số), SRI-03 (Macro F1, confusion matrix), SRI-04 (F1 từng trường), SRI-05 (độ phủ câu hỏi, câu hứa hẹn);
- test `ai_eval/tests/test_ai1_acceptance.py`.

Chấm với Gemini thật (`gemini-3.5-flash-lite`, 07/12/2026) phát hiện lỗi chỉ lộ ra khi gọi model thật: prompt v3 không nêu tên trường chuẩn nên Gemini tự đặt khóa (`pickup_time`, `weight`, `delivery_destination`) và trả giá trị chưa chuẩn hóa ("khoảng 800kg"), rule loại gần hết trường. Đã sửa prompt trong `intake.py` (lên `ai1-intake-v4`): liệt kê tên trường lấy từ `SERVICE_FIELDS`, định dạng ISO 8601 +07:00, số kg, không suy dữ liệu. Phần sửa chỉ nằm ở chuỗi prompt và hằng số đầu file, không trùng vùng nhánh AI1 đã sửa.

Kết quả prompt v4 với Gemini: SRI-01 không có giá trị sai, giữ đủ con số; SRI-03 Macro F1 1,00; SRI-04 F1 điện thoại 1,00, ngày giờ 0,995, khối lượng 1,00; SRI-05 câu hỏi hứa hẹn 0. **SRI-05 độ phủ câu hỏi 92–93%, chưa đạt 95%**: model vẫn tự suy `min_capacity_kg` từ tên loại xe (nên thêm rule chặn trong `validate_output`), và vài nhãn của bộ dự thảo cần SAL chốt (chi tiết trong `ai_eval/ai1/README.md`).

SRI-02: Quang đã làm trên nhánh `AI1` (commit `45ba590`), chưa mở PR vào `main`.
