# Chỗ core chưa hỗ trợ và cách dịch vụ AI làm vòng

Core giữ nguyên, không sửa. File này ghi lại các giới hạn đã gặp, để nhóm biết khi thiết kế tính năng và để đề xuất cho giai đoạn sau.

## Trạng thái SRI ở lớp dịch vụ AI

- SAL có thể lưu snapshot review mới cho nội dung chuẩn hóa, nhãn dịch vụ/ý định, field trích xuất và handoff summary; bản kết quả trước vẫn giữ nguyên output.
- Câu hỏi dịch vụ `UNKNOWN` được giữ bắt buộc. Mâu thuẫn giữa dữ liệu hiện có và nội dung mới được so sánh, hiển thị cặp giá trị và hỏi SAL xác nhận; các mốc thời gian sai thứ tự cũng bị đánh dấu. SAL có thể xác nhận gợi ý liên hệ kèm đoạn nguồn. Contact evidence không nằm trong `ai_results`.
- Test hiện có là smoke/regression test cho logic và luồng API, không phải đánh giá nghiệm thu. Chưa có bộ 100/50 case được SAL/Process Owner gắn nhãn; vì vậy chưa kết luận Macro F1 ≥ 0,85, F1 từng field hoặc độ bao phủ câu hỏi.

| # | Thiếu ở core | Ảnh hưởng | Cách làm hiện tại | Đề xuất sau này |
|---|---|---|---|---|
| 1 | `POST /api/sales/requests` không dùng `Idempotency-Key` | Gửi lại sau timeout có thể tạo hai yêu cầu | `pending_action` chỉ gửi một lần. Timeout thì ghi `OUTCOME_UNKNOWN`, người dùng tự kiểm trên cổng nội bộ trước khi làm lại | Core dùng `idempotent_write` cho endpoint này |
| 2 | `PATCH /api/sales/requests/{code}` không đổi được `service_type`, `service_data` | Bản trích xuất (SRI-04) và loại dịch vụ AI đề xuất (SRI-03) không ghi ngược vào yêu cầu đã có | Bản SAL review lưu thành snapshot trong `ai.db`; tóm tắt, câu hỏi và điểm chưa rõ được đề xuất trong `clarification`. Yêu cầu nội bộ mới thì tạo bằng `POST /api/sales/requests` | Endpoint cập nhật `service_data` có `version` |
| 3 | Không có webhook hay sự kiện khi có yêu cầu mới | SRI-02 không chạy ngay lúc khách gửi | Chạy khi người dùng mở hồ sơ trên cổng AI. Có thể thêm job quét `GET /api/sales/requests?status=NEW` theo chu kỳ | Core phát sự kiện hoặc có `updated_since` |
| 4 | Core không bật CORS | Trình duyệt không gọi core trực tiếp từ origin khác | `ai_web` dùng proxy của Vite: một origin, cookie phiên dùng chung | Nếu deploy tách domain thì cần reverse proxy cùng origin |
| 5 | Chỉ DSP, WHS upload được tệp (`POST /api/attachments`) | SAL, FIN không đưa chứng từ lên core để AI đọc | Tệp chứng từ cho AI (IDP) tải thẳng lên dịch vụ AI, cùng giới hạn loại và dung lượng. Tệp đã có trên core thì đọc qua `GET /api/attachments/{code}` | — |
| 6 | Chưa có API dashboard (ADM-05/06) | MAA-01/02 chưa có metric chuẩn để đối chiếu | AI5 tự tính trong `ai_service` từ API danh sách. Khi có ADM-05 thì đối chiếu cho khớp | — |
| 7 | Không có API liệt kê sự cố, khoản thu của mọi đơn | WAA-05, PAD-03 phải gọi nhiều lần | Lặp qua danh sách chuyến/đơn rồi gọi chi tiết | API danh sách có bộ lọc theo ngày |
| 8 | Phiên core hết hạn sau 30 phút không hoạt động | Job nền dài bị 401 giữa chừng | `ServiceSession` tự đăng nhập lại một lần khi gặp 401 | — |
| 9 | Core trả 403 (không phải 401) khi tài khoản bị khóa | Cổng AI hiện "không có quyền" thay vì đưa về màn đăng nhập | Giữ nguyên mã lỗi của core | — |
