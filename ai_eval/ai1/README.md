# AI1 — Tiếp nhận yêu cầu khách hàng

Tính năng được đăng ký là `ai1_customer_intake`, chỉ cho vai trò SAL, mức A1. Endpoint `POST /ai/intake/analyze` nhận nội dung khách gửi, thông tin liên hệ do SAL nhập và mã hồ sơ hiện có (nếu đang làm rõ hồ sơ).

## Luồng

1. AI tạo bản chuẩn hóa tách biệt; nội dung gốc không bị thay đổi. Chỉ áp dụng thay đổi có đoạn nguồn khớp văn bản gốc.
2. AI đề xuất loại dịch vụ, ý định và thông tin nghiệp vụ có `source_text`/độ tin cậy. Các trường trích xuất không có bằng chứng trong nội dung bị loại.
3. Ưu tiên được tính bằng rule minh bạch trên dấu hiệu khẩn cấp/sự cố và thời hạn; không dựa trên PII.
4. Danh sách trường thiếu được tính từ schema dịch vụ bằng code. Câu hỏi AI chỉ được hiển thị nếu khóa câu hỏi là trường còn thiếu.
5. Khi hồ sơ mới đủ contact và toàn bộ trường bắt buộc đạt confidence ≥ 0.90, AI tạo pending action POST. Với hồ sơ `NEW`/`CLARIFYING`, câu hỏi làm rõ tạo pending PATCH. Chỉ SAL xác nhận pending action mới gọi core API.
6. Tắt AI hoặc lỗi model/core thì người dùng tiếp tục xử lý trên cổng Stage 1.

Thông tin liên hệ nhập riêng không được gửi sang model. `ai_results` lưu đầu ra chuẩn hóa, trích xuất có source span và tóm tắt để SAL review/feedback theo phiên bản; API chỉ giữ bản gốc để đối chiếu trong response của lần phân tích hiện tại, không tạo log đầu vào riêng. Pending action lưu contact cần thiết cho payload tạo yêu cầu.

## Chạy eval baseline

```powershell
.\.venv\Scripts\python.exe -m ai_eval.runner ai_eval\ai1\sri03_smoke.jsonl --predict ai_eval.ai1_baseline:predict --score ai_eval.ai1_baseline:score --versions baseline=keyword-v1 --out ai_eval\reports
```

`SRI-03` smoke có 12 case tổng hợp, chỉ là baseline kỹ thuật. Nó không thay cho tập nghiệm thu của SRS (100+ trường hợp cho SRI-01, 50+ cho SRI-05 và tập test riêng có SAL gắn nhãn cho SRI-03/04). Không dùng dữ liệu thật hoặc bật Gemini trước khi được duyệt và ẩn danh.

## Ghi chú phạm vi

SRI-02 phát hiện yêu cầu trùng là mục “nếu còn thời gian”, chưa nằm trong luồng bắt buộc này. Các target API ghi core vẫn giới hạn trong allowlist nền tảng; không thêm API ghi mới.
