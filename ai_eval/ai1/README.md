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

## Ghi chú phạm vi

SRI-02 phát hiện yêu cầu trùng là mục “nếu còn thời gian”. AI1 và WAA-01 hiện dò yêu cầu đang mở theo liên hệ chính xác hoặc gợi ý nội dung tương đồng bằng các field dịch vụ; chỉ SAL quyết định, không tự gộp hay ghi Core. SRS yêu cầu tối đa 5 ứng viên và nghiệm thu precision@5 ≥ 0,85, recall ≥ 0,80. Code hiện trả tối đa 10 ứng viên; chưa có thao tác SAL lưu quyết định trùng/bổ sung/không trùng hoặc tập cặp nhãn được duyệt để đo các metric này. Việc dò chạy khi SAL khởi chạy phân tích/Agent, không tự kích hoạt lúc Core nhận yêu cầu. Không có webhook/endpoint ghi mới; thao tác Core tiếp tục theo allowlist hiện hành.
