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
| 6 | Dashboard có từ FE2 (`/api/fe2/dashboard`), nhưng chỉ đếm theo trạng thái hiện tại | Đối soát theo ngày phải tự lọc | WAA-05 dùng drilldown `/api/fe2/dashboard/{metric}` (lọc theo vai trò của core) và API danh sách | — |
| 7 | Không có API liệt kê sự cố, khoản thu của mọi đơn | WAA-05 phải gọi nhiều lần | Khoản thu trong ngày lấy từ `payments_period`, số tham chiếu và phụ phí lấy từ chi tiết đơn; sự cố lấy từ chi tiết chuyến. Mỗi nguồn đọc tối đa 100 hồ sơ chi tiết, vượt thì snapshot ghi PARTIAL | API danh sách có bộ lọc theo ngày |
| 8 | Phiên core hết hạn sau 30 phút không hoạt động | Job nền dài bị 401 giữa chừng | `ServiceSession` tự đăng nhập lại một lần khi gặp 401 | — |
| 9 | Core trả 403 (không phải 401) khi tài khoản bị khóa | Cổng AI hiện "không có quyền" thay vì đưa về màn đăng nhập | Giữ nguyên mã lỗi của core | — |
| 10 | Core chặn trùng số tham chiếu khoản thu trong cùng một đơn, không chặn giữa các đơn | Một chứng từ chuyển khoản có thể bị ghi cho hai đơn | WAA-05 báo `PAYMENT_DUPLICATE_REFERENCE` cho FIN | Kiểm trùng tham chiếu toàn hệ thống |
| 11 | Không có thao tác đổi thời gian dự kiến của lô kho, không sửa thông tin dịch vụ của đơn sau khi chốt | Khách đổi giờ gửi kho hoặc đổi địa chỉ không xử lý được bằng thao tác chuẩn | WAA-04 kết luận "cần ngoại lệ", nêu lựa chọn phụ phí hoặc hủy theo BR-15 | Quy trình đề nghị thay đổi có phê duyệt |
| 12 | `business_documents/` là bản nhóm tự soạn từ SRS, chưa được Process Owner duyệt | Trích dẫn POL/SOP/TPL trong WAA-02 dựa trên bản soạn thử | WAA-02 trích bản ACTIVE theo vai trò người dùng; rule leo thang vẫn ghi "chờ Process Owner chốt" | Process Owner duyệt tài liệu và rule leo thang |
| 13 | Hai định nghĩa "chuyến quá hạn" trong core: cờ `overdue` của `/api/trips` tính cả chuyến `UNASSIGNED` đã qua giờ cam kết, còn chỉ số dashboard `trips_overdue` chỉ tính chuyến `ASSIGNED`, `PICKED_UP`, `IN_TRANSIT` | Số `TRIP_OVERDUE` của WAA-05 có thể lớn hơn số trên dashboard | WAA-05 giữ cờ của `/api/trips` (đúng TRN-05: qua giờ cam kết mà chưa giao xong). Test 10 ngày tách riêng phần chuyến `UNASSIGNED` khi so với dashboard | Chủ dashboard FE2 thống nhất một định nghĩa |
| 14 | Các câu ví dụ MAA-01 vượt danh sách dashboard: "đơn có nguy cơ trễ hôm nay", "nợ quá hạn trên 7 ngày", "xe có lịch liền nhau quá sát" | Chưa thể trả lời đủ các ví dụ SRS bằng chỉ số hiện có | AI6 giữ phạm vi dashboard theo `PHAN_CONG_NGAN_AI.md`, từ chối các điều kiện này, không bỏ điều kiện rồi trả tổng. Dự báo nguy cơ trễ thuộc Section 4 đã bỏ; ngưỡng tuổi nợ và khoảng cách lịch xe cần truy vấn/rule riêng | Thống nhất phạm vi và định nghĩa rule trước khi mở rộng; hiện chưa đạt các ví dụ SRS này |

MAA-01 đã hiển thị định nghĩa `trips_overdue` và sự khác biệt tại mục #13 trong danh sách lựa chọn và kết quả. Mô tả được đối chiếu với `backend/fe2_reports.py`; AI chỉ đọc API Core, không truy vấn DB Core hoặc đổi cách đếm.

## MAA-02: giới hạn nguồn và đánh giá (03/12/2026)

| Yêu cầu | Hiện trạng Core API | Cách MAA-02 xử lý | Kiểm chứng còn cần |
|---|---|---|---|
| Lịch xe, chuyến/thuê bắt đầu trong ngày | `/api/fe2/schedule`, `/api/trips`, `/api/rentals` | Quét theo ngày Việt Nam; rule `VEHICLE_SCHEDULE_TODAY`, `TRIP_START_TODAY`, `RENTAL_START_TODAY` | Test với booking thật và mốc ranh giới ngày |
| Chuyến quá hạn | `/api/trips` tính cả `UNASSIGNED`; dashboard loại trạng thái này | `TRIP_UNASSIGNED_OVERDUE` riêng; `TRIP_OVERDUE` đối chiếu dashboard | Chủ dashboard xác nhận định nghĩa thống nhất |
| Lô chờ nhập/xuất | Danh sách lô có trạng thái và tồn; API chi tiết có `expected_out_at` | Hiện lô chờ nhập và lô còn tồn đến hạn xuất hôm nay; đọc chi tiết từng lô `IN_STORAGE` | Core có thể thêm bộ lọc theo mốc để giảm số lần gọi khi dữ liệu lớn |
| Hồ sơ thiếu | Chi tiết chuyến có `delivery_evidence`; chứng từ kho có trạng thái | Theo quyết định nghiệp vụ: báo chuyến `DELIVERED` thiếu bằng chứng (Critical), lô còn chứng từ `DRAFT` (High) | Các loại hồ sơ thiếu khác vẫn cần quy tắc riêng |
| Khoản thu đến hạn | Drilldown `receivables_balance` có số dư và `payment_due_date` | Hiện đơn còn phải thu đến hạn hôm nay hoặc đã quá hạn | Process Owner xác nhận có cần cảnh báo trước hạn 1–N ngày |
| Rủi ro | Chuyến/thuê có hạn bắt đầu hoặc cam kết và trạng thái phân công | Theo quyết định nghiệp vụ: chuyến `UNASSIGNED` còn dưới 24 giờ đến hạn, thuê `UNASSIGNED` còn dưới 24 giờ đến giờ bắt đầu (High) | Rủi ro khác ngoài hai rule này chưa có định nghĩa |
| Sự cố chưa đóng | Chỉ có trong chi tiết từng chuyến; chưa có API danh sách | Quét chi tiết từng chuyến, gộp sự cố `OPEN` thành một mục Critical/chuyến | Core bổ sung danh sách sự cố OPEN có phân trang để giảm số lần gọi khi dữ liệu lớn |

Các nguồn lỗi được ghi riêng trong `quality.missing_sources`; `quality.critical_complete=false` khi không thể kiểm chứng. Mục từ nguồn còn tốt vẫn hiển thị; mục cũ của nguồn lỗi không được giữ như thể còn hiện hành. Dấu thời gian nguồn lỗi lấy từ lần bản tin trước nếu có. Đánh giá 10 ngày ở repo hiện là **mô phỏng**, không phải pilot vận hành thực tế 10 ngày; chưa tuyên bố đạt tiêu chí pilot. Mức ưu tiên và ngưỡng 24 giờ ở trên đã được người dùng xác nhận trong cuộc trao đổi ngày 03/12/2026.

## MAA-05: dữ liệu lịch sử và ngưỡng

Lượt gọi model cũ chưa lưu phiên bản prompt, nên báo cáo gộp chúng vào nhóm “Chưa ghi nhận (bản cũ)”. Không gán chúng cho prompt ACTIVE hiện nay vì có thể sai lịch sử. `eval_report` của component ACTIVE hiện là chuỗi tham chiếu do ADM nhập; báo cáo cảnh báo khi rỗng nhưng chưa xác minh nội dung báo cáo eval hay việc phiên bản đó đã đạt chuẩn. Ngưỡng lỗi, p95 và phản hồi hiện cấu hình ở backend với giá trị mặc định thử nghiệm; Process Owner cần xác nhận ngưỡng dùng để nghiệm thu.
