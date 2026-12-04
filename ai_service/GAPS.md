# Chỗ core chưa hỗ trợ và cách dịch vụ AI làm vòng

Core giữ nguyên, không sửa. File này ghi lại các giới hạn đã gặp, để nhóm biết khi thiết kế tính năng và để đề xuất cho giai đoạn sau.

## Trạng thái SRI ở lớp dịch vụ AI

- SAL có thể lưu snapshot review mới cho nội dung chuẩn hóa, nhãn dịch vụ/ý định, field trích xuất và handoff summary; bản kết quả trước vẫn giữ nguyên output.
- Câu hỏi dịch vụ `UNKNOWN` được giữ bắt buộc. Mâu thuẫn giữa dữ liệu hiện có và nội dung mới được so sánh, hiển thị cặp giá trị và hỏi SAL xác nhận; các mốc thời gian sai thứ tự cũng bị đánh dấu. SAL có thể xác nhận gợi ý liên hệ kèm đoạn nguồn. Contact evidence không nằm trong `ai_results`.
- SRI-02 có dò liên hệ trùng và gợi ý nội dung tương đồng khi SAL chạy AI1/WAA-01; kết quả chỉ để SAL xem, không tự gộp. SRS yêu cầu tối đa 5 ứng viên và đánh giá precision@5 ≥ 0,85, recall ≥ 0,80; code hiện trả tối đa 10 ứng viên và chưa có tập cặp do SAL/Process Owner gắn nhãn, thao tác feedback SAL hoặc trigger Core khi nhận yêu cầu.
- Test hiện có là smoke/regression test cho logic và luồng API, không phải đánh giá nghiệm thu. Chưa có bộ 100/50 case được SAL/Process Owner gắn nhãn; vì vậy chưa kết luận Macro F1 ≥ 0,85, F1 từng field hoặc độ bao phủ câu hỏi.

| # | Thiếu ở core | Ảnh hưởng | Cách làm hiện tại | Đề xuất sau này |
|---|---|---|---|---|
| 1 | `POST /api/sales/requests` không dùng `Idempotency-Key` | Gửi lại sau timeout có thể tạo hai yêu cầu | `pending_action` chỉ gửi một lần. Timeout thì ghi `OUTCOME_UNKNOWN`, người dùng tự kiểm trên cổng nội bộ trước khi làm lại | Core dùng `idempotent_write` cho endpoint này |
| 2 | `PATCH /api/sales/requests/{code}` không đổi được `service_type`, `service_data` | Bản trích xuất (SRI-04) và loại dịch vụ AI đề xuất (SRI-03) không ghi ngược vào yêu cầu đã có | Bản SAL review lưu thành snapshot trong `ai.db`; tóm tắt, câu hỏi và điểm chưa rõ được đề xuất trong `clarification`. Yêu cầu nội bộ mới thì tạo bằng `POST /api/sales/requests` | Endpoint cập nhật `service_data` có `version` |
| 3 | Không có webhook hay sự kiện khi có yêu cầu mới | SRI-02 không chạy tự động đúng thời điểm khách gửi | Dò ứng viên trùng khi SAL chạy phân tích AI1 hoặc WAA-01; quét read-only các yêu cầu đang mở, giới hạn 400 hồ sơ và đánh dấu kết quả bị cắt. Không tự gộp/ghi Core | Core phát sự kiện hoặc có `updated_since` nếu cần phát hiện tức thời |
| 4 | Core không bật CORS | Trình duyệt không gọi core trực tiếp từ origin khác | `ai_web` dùng proxy của Vite: một origin, cookie phiên dùng chung | Nếu deploy tách domain thì cần reverse proxy cùng origin |
| 5 | Chỉ DSP, WHS upload được tệp (`POST /api/attachments`) | SAL, FIN không đưa chứng từ lên core để AI đọc | Tệp chứng từ cho AI (IDP) tải thẳng lên dịch vụ AI, cùng giới hạn loại và dung lượng. Tệp đã có trên core thì đọc qua `GET /api/attachments/{code}` | — |
| 6 | Dashboard có từ FE2 (`/api/fe2/dashboard`), nhưng chỉ đếm theo trạng thái hiện tại | Đối soát theo ngày phải tự lọc | WAA-05 dùng drilldown `/api/fe2/dashboard/{metric}` (lọc theo vai trò của core) và API danh sách | — |
| 7 | Không có API liệt kê sự cố, khoản thu của mọi đơn | WAA-05 phải gọi nhiều lần | Khoản thu trong ngày lấy từ `payments_period`, số tham chiếu và phụ phí lấy từ chi tiết đơn; sự cố lấy từ chi tiết chuyến. Mỗi nguồn đọc tối đa 100 hồ sơ chi tiết, vượt thì snapshot ghi PARTIAL | API danh sách có bộ lọc theo ngày |
| 8 | Phiên core hết hạn sau 30 phút không hoạt động | Job nền dài bị 401 giữa chừng | `ServiceSession` tự đăng nhập lại một lần khi gặp 401 | — |
| 9 | Core trả 403 (không phải 401) khi tài khoản bị khóa | Cổng AI hiện "không có quyền" thay vì đưa về màn đăng nhập | Giữ nguyên mã lỗi của core | — |
| 10 | Core chặn trùng số tham chiếu khoản thu trong cùng một đơn, không chặn giữa các đơn | Một chứng từ chuyển khoản có thể bị ghi cho hai đơn | WAA-05 báo `PAYMENT_DUPLICATE_REFERENCE` cho FIN | Kiểm trùng tham chiếu toàn hệ thống |
| 11 | Không có thao tác đổi thời gian dự kiến của lô kho, không sửa thông tin dịch vụ của đơn sau khi chốt | Khách đổi giờ gửi kho hoặc đổi địa chỉ không xử lý được bằng thao tác chuẩn | WAA-04 kết luận "cần ngoại lệ", nêu lựa chọn phụ phí hoặc hủy theo BR-15 | Quy trình đề nghị thay đổi có phê duyệt |
| 12 | `business_documents/` là bản nhóm tự soạn từ SRS, chưa được Process Owner duyệt | Trích dẫn POL/SOP/TPL trong WAA-02 dựa trên bản soạn thử | WAA-02 trích bản ACTIVE theo vai trò người dùng; rule leo thang vẫn ghi "chờ Process Owner chốt" | Process Owner duyệt tài liệu và rule leo thang |
| 13 | Hai định nghĩa "chuyến quá hạn" trong core: cờ `overdue` của `/api/trips` tính cả chuyến `UNASSIGNED` đã qua giờ cam kết, còn chỉ số dashboard `trips_overdue` chỉ tính chuyến `ASSIGNED`, `PICKED_UP`, `IN_TRANSIT` | Số `TRIP_OVERDUE` của WAA-05 có thể lớn hơn số trên dashboard | WAA-05 giữ cờ của `/api/trips` (đúng TRN-05: qua giờ cam kết mà chưa giao xong). Test 10 ngày tách riêng phần chuyến `UNASSIGNED` khi so với dashboard | Chủ dashboard FE2 thống nhất một định nghĩa |
