# Quang (AI1, Section 1): đối chiếu với 01_AI_Requirements.pdf

- **Ngày rà:** 04/12/2026.
- **Mốc merge nền:** `main` tại `1097ccf` (sau PR #17); nội dung dưới đây đã đối chiếu thêm các thay đổi AI1 đang có trong worktree.
- **Phạm vi được giao:** SRI-01, SRI-03, SRI-04, SRI-05. SRI-02 là mục “nếu còn thời gian” theo [`PHAN_CONG_NGAN_AI.md`](../../PHAN_CONG_NGAN_AI.md).
- **Nguồn rà:** `ai_service/intake.py`, `ai_service/duplicate_detection.py`, `ai_service/waa/request_completion.py`, màn SAL trong `ai_web/`, các test AI1/WAA-01 và `01_AI_Requirements.pdf`.

## Kết luận

Luồng AI1 có chức năng chuẩn hóa, phân loại, trích xuất, làm rõ và SAL review; thao tác ghi Core chỉ được đề xuất qua pending action để SAL xác nhận. WAA-01 sau merge dùng lại các bước intake, đồng thời có dò yêu cầu tương tự. Điều này chứng minh có luồng code và test hồi quy, **không đồng nghĩa các tiêu chí nghiệm thu SRS đã đạt**.

| Yêu cầu | Đã có trong code | Còn thiếu / chưa chứng minh theo SRS |
|---|---|---|
| **SRI-01 — Chuẩn hóa** | Bản đề xuất tách khỏi nội dung gốc, hiển thị song song, SAL có thể sửa; chỉ áp dụng thay đổi có đoạn nguồn khớp. Phát hiện ngày số mơ hồ và giữ nguyên để SAL kiểm tra. | Chưa có tập ≥100 yêu cầu được duyệt để chứng minh không sai trường định danh/số lượng trong 100% case và ≥90% bản chuẩn hóa được SAL chấp nhận/chỉ sửa nhỏ. Chưa đo thời gian xử lý trung vị so với quy trình không hỗ trợ. |
| **SRI-02 — Trùng/liên quan (tùy chọn)** | AI1 và WAA-01 có dò liên hệ trùng và gợi ý nội dung tương đồng; SAL xem ứng viên, không tự gộp. | Lệch SRS: bộ dò hiện có thể trả tối đa 10 ứng viên, SRS yêu cầu tối đa 5. Chưa có SAL action để xác nhận trùng, liên kết là yêu cầu bổ sung hoặc đánh dấu không trùng và lưu quyết định làm feedback. Chưa giới hạn rõ “hồ sơ gần đây”. Chưa có tập cặp nhãn để đo precision@5 ≥0,85 và recall ≥0,80; chưa theo dõi tỷ lệ cảnh báo bị bỏ qua. Không có trigger khi Core nhận yêu cầu. |
| **SRI-03 — Phân loại/ưu tiên** | Có đề xuất dịch vụ, ý định, confidence/điểm và dấu hiệu ưu tiên dựa trên rule; có trạng thái `UNKNOWN`. SAL sửa được dịch vụ/ý định; ưu tiên được tính và hiển thị theo rule. | Bộ smoke tổng hợp 12 case không phải tập test độc lập. Chưa có Macro F1 ≥0,85 và confusion matrix cho dịch vụ; chưa chốt/đo ngưỡng riêng cho ý định, ưu tiên, recall case khẩn cấp và false alarm. UI chưa có bước SAL xác nhận/ghi ưu tiên vào hàng đợi. Confidence chưa được chứng minh là xác suất đã hiệu chỉnh. |
| **SRI-04 — Trích xuất** | Field dịch vụ có source span, confidence, trạng thái; kiểm tra kiểu/nguồn bằng rule và SAL có thể sửa trước khi xác nhận. Số điện thoại/email/người liên hệ có gợi ý regex kèm nguồn; SAL cũng nhập contact thủ công. | Chưa có tập nhãn để tính precision/recall/F1 từng field: SRS đặt F1 ≥0,90 cho điện thoại, ngày giờ, khối lượng/số lượng và ≥0,80 cho địa chỉ tự do. Contact hiện là nhập tay/gợi ý regex, không phải field service-data do model trích xuất. Core chưa hỗ trợ cập nhật `service_type`/`service_data` cho hồ sơ hiện hữu; chỉnh sửa các field đó chỉ lưu ở snapshot AI. |
| **SRI-05 — Làm rõ/bàn giao** | Tính trường thiếu theo schema, giữ câu hỏi về `UNKNOWN` và mâu thuẫn, lọc câu hỏi không an toàn; tạo handoff có dữ liệu, phần thiếu, deadline và mã hồ sơ. SAL sửa/sao chép được; không tự gửi. PATCH/POST chỉ chờ SAL xác nhận. | Chưa có ≥50 case được duyệt để đo coverage câu hỏi ≥95%, không hỏi lại field đã xác nhận và điểm hữu ích trung bình ≥4/5. Summary có mã hồ sơ tham chiếu nhưng chưa phải deep link tới hồ sơ; cần xác nhận mã có đáp ứng yêu cầu “liên kết hồ sơ” hay không. |

`ai_eval/ai1/sri03_smoke.jsonl` có 12 case tổng hợp, chỉ là baseline kỹ thuật. Test unit/API và WAA-01 trace không thay thế các tập nghiệm thu SRI được SAL tạo nhãn và Process Owner kiểm tra mẫu. Không tự tạo nhãn thay người duyệt hoặc tuyên bố đạt metric khi chưa có dữ liệu. Chi tiết giới hạn tích hợp Core ở [`GAPS.md`](../GAPS.md); hướng dẫn baseline ở [`ai_eval/ai1/README.md`](../../ai_eval/ai1/README.md).

## SRI-02 — chi tiết trạng thái triển khai (tùy chọn)

AI1 intake và WAA-01 dùng chung [`duplicate_detection.py`](../duplicate_detection.py). Bộ dò đọc danh sách yêu cầu đang mở, tối đa 400 hồ sơ; so khớp chính xác điện thoại/email/mã khách hàng nếu có, rồi lấy chi tiết tối đa 40 hồ sơ để tìm các field dịch vụ có nội dung tương đồng. AI1 có thể giới hạn theo nhãn dịch vụ đã phân loại; WAA-01 chạy bước duplicate trước khi phân loại nên dò nội dung qua các dịch vụ. Kết quả không trả dữ liệu liên hệ.

Đây là heuristic để SAL xem, không phải điểm xác suất đã hiệu chỉnh. Khi có ứng viên, WAA-01 mặc định dừng để SAL xem và có thể chọn tiếp tục; màn AI1 chỉ hiển thị danh sách, chưa có thao tác lưu quyết định trùng/bổ sung/không trùng. Core chưa phát sự kiện khi tạo yêu cầu nên việc dò chỉ chạy khi SAL khởi chạy phân tích AI1 hoặc WAA-01. Giới hạn danh sách có thể làm kết quả không bao phủ toàn bộ yêu cầu và UI báo khi bị cắt.

**Việc cần làm nếu đưa SRI-02 vào nghiệm thu:** giới hạn hiển thị còn tối đa 5 ứng viên; bổ sung các lựa chọn SAL và lưu feedback theo phạm vi được duyệt; xác định cửa sổ “gần đây” và cách xử lý khi quét bị cắt; tạo tập cặp trùng/không trùng được SAL gắn nhãn, Process Owner kiểm tra, rồi đo precision@5/recall. Nếu yêu cầu phát hiện ngay lúc Core tạo hồ sơ, cần webhook/sự kiện hoặc API truy vấn tăng dần từ Core.

## Lỗi fake classifier tìm thấy và đã sửa

Fake provider trước đây kiểm tra từ khóa kho trước tín hiệu vận tải, khiến “Cần xe 5 tấn chở 3 tấn hàng từ kho Bình Dương về Q7” bị gán `WAREHOUSE`. Đã ưu tiên nhận diện “thuê xe” trước, hành động vận tải trước từ khóa kho; thêm test hồi quy qua WAA-01 vì Agent dùng chung handler. Đây chỉ là sửa baseline offline, không chứng minh chất lượng phân loại của Gemini hoặc đạt Macro F1 SRI-03.

## Ảnh hưởng của WAA-01 sau merge

WAA-01 trong `ai_service/waa/request_completion.py` ghép lại intake thành các tool có trace:

1. Gọi `duplicate_detection.find_similar_requests`; nếu có ứng viên thì mặc định dừng để SAL xem, SAL có thể chọn bỏ qua.
2. Gọi `intake.call_model(..., feature=FEATURE)`, sau đó kiểm tra bằng `validate_output` và `required_missing`.
3. Gọi `prepare_review` để tạo câu hỏi/handoff và `save_review` để lưu snapshot cùng pending action; Core chỉ được ghi sau SAL xác nhận.
4. Tra SOP-SAL-001/POL-SAL-001 qua tool `tra_cuu_quy_dinh`; đề xuất ghi qua `save_draft` (`PROPOSE_WRITE`) và chỉ dùng hai API ghi trong `WRITE_ALLOWLIST`.

Các hợp đồng/phụ thuộc cần giữ ổn định khi sửa `intake.py`:

- WAA-01 gọi trực tiếp `validate_input`, `call_model`, `validate_output`, `prepare_review`, `save_review`, `request_info`, `required_missing`, `_extract_contact_evidence`, `_valid_service_value` và `_redact_pii_for_storage` (qua `_mask`).
- Dùng `REQUIRED_FIELDS`, `SERVICE_TYPE_LABELS`, `ExtractedValue` và `fake_handler` để kiểm tra schema, tra policy và chạy provider offline.
- `save_review` gọi nội bộ `private_values_of` để che PII trước khi lưu và tạo pending action; thay đổi quy tắc này cũng ảnh hưởng tới Agent.
- Bộ dò trùng là helper riêng dùng chung; thay đổi schema kết quả/giới hạn quét phải giữ tương thích với policy dừng, response WAA-01 và màn SAL AI1.
- `feature=FEATURE` tách kết quả WAA-01 khỏi metric và lịch sử của `ai1_customer_intake`.

`test_waa01_traces_eval.py` kiểm tra 30 trace về chuỗi tool, điều kiện dừng và đề xuất ghi; không đo Macro F1 SRI-03 hay precision@5/recall SRI-02. Khi sửa hợp đồng trên, chạy ít nhất `test_intake_helpers.py`, `test_waa01_request_completion.py` và `test_waa01_traces_eval.py`.

## Kiểm tra đã chạy

- `ai_service/tests` và `ai_eval/tests`: **289 passed, 1 skipped** trên Windows; fixture JSONL được đọc tường minh bằng UTF-8. Có một cảnh báo deprecation Starlette/httpx.
- `ai_web` production build thành công; `git diff --check` sạch.

Các kết quả trên là kiểm thử hồi quy/build, không thay thế đánh giá nghiệm thu bằng dataset SRI do SAL/Process Owner duyệt. Mốc kiểm thử ghi nhận trước khi cập nhật tài liệu này.
