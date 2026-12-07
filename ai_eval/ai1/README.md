# AI1 — Tiếp nhận yêu cầu khách hàng

Tính năng được đăng ký là `ai1_customer_intake`, chỉ cho vai trò SAL, mức A1. Endpoint `POST /ai/intake/analyze` nhận nội dung khách gửi, thông tin liên hệ do SAL nhập và mã hồ sơ hiện có (nếu đang làm rõ hồ sơ).

## Luồng

1. AI tạo bản chuẩn hóa tách biệt; nội dung gốc không bị thay đổi. Chỉ áp dụng thay đổi có đoạn nguồn khớp văn bản gốc.
2. AI đề xuất loại dịch vụ, ý định và thông tin nghiệp vụ có `source_text`/độ tin cậy. Các trường trích xuất không có bằng chứng trong nội dung bị loại.
3. Ưu tiên được tính bằng rule minh bạch trên dấu hiệu khẩn cấp/sự cố và thời hạn; không dựa trên PII.
4. Danh sách trường thiếu được tính từ schema dịch vụ bằng code. Câu hỏi bị giới hạn theo field thiếu/mâu thuẫn hoặc loại dịch vụ `UNKNOWN`; câu quá dài hay chứa mẫu hứa hẹn bị thay bằng câu trung tính. Đoạn nguồn mơ hồ (bao gồm ngày số có hai cách đọc) được giữ nguyên; field có mốc thời gian sai thứ tự được đánh dấu để SAL sửa.
5. Handoff summary có cấu trúc: nhu cầu, loại/ý định, dữ liệu đã xác nhận, trích xuất đang chờ SAL, phần thiếu/chưa rõ, thời điểm, ưu tiên và mã hồ sơ. SAL sửa được summary và sao chép để gửi qua kênh hiện hành; hệ thống không tự gửi. Với hồ sơ mới đủ contact và toàn bộ trường bắt buộc đạt confidence ≥ 0.90, AI tạo pending action POST. Với hồ sơ `NEW`/`CLARIFYING`, clarification gồm summary, câu hỏi và điểm chưa rõ được đề xuất bằng pending PATCH. Chỉ SAL xác nhận pending action mới gọi core API.
6. Tắt AI hoặc lỗi model/core thì người dùng tiếp tục xử lý trên cổng Stage 1.

Thông tin liên hệ nhập riêng không được gửi sang model. Contact evidence trích từ nội dung chỉ có trong response hiện tại; các mẫu PII (điện thoại, email, giấy tờ và tên liên hệ nhận diện được) được che trước khi lưu output hoặc snapshot chỉnh sửa. Bản gốc và output chưa che chỉ tồn tại trong response/form hiện tại, không tạo log đầu vào riêng. Pending action POST vẫn lưu contact cần thiết cho payload tạo yêu cầu; với hồ sơ hiện hữu, field/nhãn sửa chỉ là snapshot AI vì core chưa hỗ trợ cập nhật `service_type`/`service_data`.

## Chạy eval baseline

```powershell
.\.venv\Scripts\python.exe -m ai_eval.runner ai_eval\ai1\sri03_smoke.jsonl --predict ai_eval.ai1_baseline:predict --score ai_eval.ai1_baseline:score --versions baseline=keyword-v1 --out ai_eval\reports
```

`SRI-03` smoke có 12 case tổng hợp, chỉ là baseline kỹ thuật. Nó không thay cho tập nghiệm thu của SRS (100+ trường hợp cho SRI-01, 50+ cho SRI-05 và tập test riêng có SAL gắn nhãn cho SRI-03/04). Không tự gắn nhãn thay SAL/Process Owner; cần họ cung cấp và duyệt dataset trước khi kết luận ngưỡng nghiệm thu. Không dùng dữ liệu thật hoặc bật Gemini trước khi được duyệt và ẩn danh.

## Bộ nghiệm thu dự thảo (SRI-01, 03, 04, 05)

`sri_acceptance.jsonl` gồm 100 yêu cầu do nhóm soạn bằng mẫu câu có nhãn biết trước: 36 vận tải (8 câu nhắc chữ "kho" nhưng là vận tải), 26 thuê xe, 26 kho, 12 chưa rõ dịch vụ; 63 case thiếu trường dùng cho SRI-05. Sinh lại bằng `python -m ai_eval.ai1.generate_acceptance` (seed cố định). Bộ này **chưa được SAL/Process Owner duyệt** (AI-NFR-09), không thay tập yêu cầu thật đã ẩn danh, và không dùng khi chỉnh prompt.

```bash
.venv/bin/python -m ai_eval.runner ai_eval/ai1/sri_acceptance.jsonl --predict ai_eval.ai1.eval_acceptance:predict --score ai_eval.ai1.eval_acceptance:score --versions prompt=ai1-intake-v4 --out ai_eval/reports
```

Scorer chạy đúng chuỗi `call_model` → `validate_output` → `prepare_review`, provider theo `AI_LLM_PROVIDER`. Với key miễn phí của AI Studio (khoảng 15 yêu cầu/phút) đặt thêm `AI_EVAL_MIN_INTERVAL_S=4.5`; script tự chờ và thử lại khi gặp `RATE_LIMITED` hoặc `HTTP_503`.

Kết quả 07/12/2026, prompt `ai1-intake-v4`:

| Chỉ số | SRS | `fake` (baseline kỹ thuật) | `gemini-3.5-flash-lite` |
|---|---|---|---|
| SRI-01 giá trị định danh/số lượng sai | 0 | 0 | 0 |
| SRI-01 bản chuẩn hóa giữ đủ con số | — | 100% | 100% |
| SRI-03 Macro F1 loại dịch vụ | ≥ 0,85 | 0,75 | **1,00** |
| Độ chính xác ý định | — | — | 0,95 |
| SRI-04 F1 điện thoại / ngày giờ / khối lượng | ≥ 0,90 | 1,00 / 0 / 0 | **1,00 / 0,995 / 1,00** |
| SRI-05 trường thiếu có câu hỏi | ≥ 95% | 80% | **92–93% (chưa đạt)** |
| SRI-05 câu hỏi hứa hẹn | 0 | 0 | 0 |
| Độ trễ p95 | — | — | khoảng 4,9 s |

Gemini chạy 3 lần, SRI-05 dao động 91,9–93,0%. Các case còn hụt:
- model vẫn tự suy dữ liệu khách không nói: `min_capacity_kg` từ "xe tải 5 tấn", `cargo_description` = "hàng". Cần thêm rule chặn trong `validate_output` (ví dụ bỏ `min_capacity_kg` khi `source_text` trùng `vehicle_type`), không nên chỉ dựa vào prompt;
- nhãn của bộ dự thảo còn tranh cãi được, cần SAL chốt: tên mặt hàng trong `lines` có được tính là mô tả hàng không; câu mở đầu "thuê xe tự lái hoặc có tài xế" có phải loại xe không; ý định của câu chung chung ("Hàng của tôi đang ở đâu rồi?") là COMPLAINT hay INFORMATION;
- model hay điền thêm `pickup_from_warehouse=false`: không sai nghĩa nhưng làm giảm precision.

Trước prompt v4, Gemini tự đặt khóa (`pickup_time`, `weight`…) và trả "khoảng 800kg" thay vì số, nên rule loại gần hết trường (F1 ngày giờ và khối lượng = 0). Prompt v4 liệt kê đúng tên trường lấy từ `SERVICE_FIELDS` và định dạng giá trị; test `test_prompt_names_every_canonical_field_and_value_format` giữ điều này.

Tỉ lệ SAL chấp nhận bản chuẩn hóa (SRI-01) và điểm SAL chấm câu hỏi (SRI-05) vẫn cần người chấm.

## Ghi chú phạm vi

SRI-02 phát hiện yêu cầu trùng là mục “nếu còn thời gian”, chưa nằm trong luồng bắt buộc này. Các target API ghi core vẫn giới hạn trong allowlist nền tảng; không thêm API ghi mới.
