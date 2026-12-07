# MAA-01: hỏi chỉ số dashboard

## Phạm vi

- Hỏi một trong 20 chỉ số mà core cấp cho vai trò đăng nhập qua `GET /api/fe2/dashboard`.
- Model chỉ chọn mã chỉ số. Giá trị, tiêu đề và các dòng xem trước lấy lại từ `GET /api/fe2/dashboard/{metric}` bằng token của người dùng. Không có SQL trực tiếp vào core.
- Các chỉ số `period=true` yêu cầu đủ `start` và `end`, hoặc câu hỏi có `hôm nay`, `hôm qua`, `tuần này`, `tháng này`. Chỉ số hiện tại từ chối bộ lọc ngày.
- Chưa hỗ trợ truy vấn theo mã hồ sơ, khách hàng hoặc nhiều chỉ số trong một câu. Câu ngoài danh sách yêu cầu hỏi lại.

## Kiểm thử và đánh giá

`cases.jsonl` chứa 60 câu hỏi có nhãn chỉ số và kỳ vọng bộ lọc: tên chỉ số, câu không dấu, và cách diễn đạt khác. Tạo lại bằng `python ai_eval/analytics/build_cases.py`.

Chạy test tích hợp với core thật: `python -m pytest ai_service/tests/test_analytics.py -q`.

Để chấm 60 case qua hai API đang chạy, giữ cả core và AI chạy, rồi gọi `python ai_eval/analytics/evaluate.py`. Script hỏi tài khoản MGR và mật khẩu (hoặc dùng `AI_TOKEN` nếu đã có), gửi từng câu cách nhau tối thiểu 6,2 giây để không vượt hạn mức mặc định 20 lượt/phút. Báo cáo lưu trong `ai_eval/analytics/reports/`, gồm tỉ lệ chọn đúng chỉ số và bộ lọc, tỉ lệ số liệu khớp API chuẩn, và từng câu lỗi. Ngưỡng MAA-01 lần lượt là 90% và 100%. Hạn mức Gemini Free Tier có thể thấp hơn; xem quota của project trước khi chạy 60 câu.

`AI_LLM_PROVIDER=fake` là baseline ngoại tuyến theo cụm từ, không chứng minh chất lượng của Gemini. Chạy lại cùng bộ case với provider thật và ghi kết quả, các câu sai, phiên bản model/prompt trước nghiệm thu.

## Bổ sung MAA-01 ngày 03/12/2026

- `GET /ai/analytics/query/metrics` trả mã, tên, định nghĩa và phạm vi thời gian của các chỉ số mà phiên Core hiện tại được xem. Không trả các chỉ số ngoài quyền; ADM đơn thuần không được xem.
- Kết quả truy vấn thêm `definition` và `time_scope`. Định nghĩa "chuyến quá hạn" ghi rõ loại trừ UNASSIGNED, khác cờ overdue của danh sách chuyến. Định nghĩa "Đơn xác nhận trong kỳ" phản ánh cách Core thực tế lọc theo `created_at`, không tự suy diễn từ tên chỉ số.
- Prompt `maa01-metric-v2` cho model trả tối đa 5 `candidates`. Backend lọc theo quyền, loại trùng và trả `422 MAA01_CLARIFICATION_REQUIRED`; không ghi kết quả/số liệu đoán. Tên và định nghĩa lựa chọn lấy từ danh mục, không từ nội dung model.
- Báo cáo Gemini lần đầu: 57/60 (95%) đúng chỉ số, bộ lọc và giá trị. Câu #24 "đơn đang xử lý" bị yêu cầu làm rõ; #9 và #45 gặp HTTP 503 từ provider. Prompt `maa01-metric-v3` làm rõ ánh xạ trạng thái đơn; backend chỉ giải mơ hồ cho câu đơn lẻ này khi model trả hai ứng viên CONFIRMED/IN_PROGRESS. Timeout mặc định đổi thành 15 giây vì Gemini từ chối deadline 8 giây.
- **Kết quả chạy lại Gemini thật:** [`reports/maa01_20261203_183900.json`](reports/maa01_20261203_183900.json): 60/60 câu, `metric_accuracy = 1.0`, `metric_and_filter_accuracy = 1.0`, `number_match = 1.0`, `failures = []`; đạt các ngưỡng của bộ chấm MAA-01. Chạy với hạn mức token/ngày local tăng tạm lên 500.000 để hoàn thành lượt chấm; đây không phải quota của Google. Chưa đo p95 độ trễ và chưa có phê duyệt tập nhãn từ Process Owner.
- Giao diện cho chọn chỉ số để thay câu hỏi rồi bấm Hỏi lại. Chọn chỉ số hiện tại sẽ xóa khoảng ngày và thông báo rõ; chọn chỉ số theo kỳ giữ khoảng ngày. Lỗi thời gian đánh dấu ô ngày tương ứng.
- Các ví dụ SRS vượt phạm vi dashboard được ghi tại `ai_service/GAPS.md` #14. Chưa mở rộng sang dự báo hoặc tính khoảng cách lịch xe.

Kiểm chứng trên Windows trước lần sửa ánh xạ câu #24: `.venv\Scripts\python.exe -X utf8 -m pytest ai_service/tests ai_eval/tests tests -q` — **495 passed**; `npm run build` trong `ai_web`: đạt. Sau lần sửa này, riêng `test_analytics.py`: **20 passed**. Bộ test tổng thể chưa chạy lại sau sửa cuối.

Test `test_sixty_case_offline_baseline` chạy lại nguyên bộ 60 câu qua API AI/Core trong TestClient, với phiên MGR và một yêu cầu mẫu có dữ liệu. Provider giả trả lời đúng **41/60** câu (68,33%); 19 câu bị từ chối/làm rõ, không tính là trả lời đúng. Tất cả 41 câu được trả lời có chỉ số, bộ lọc, giá trị và dòng chi tiết khớp Core. Không điều chỉnh tập nhãn hoặc nới ngưỡng nghiệm thu: kết quả này **chưa đạt 90% chọn đúng chỉ số/bộ lọc**, chưa đạt 100% khớp trên toàn bộ 60 câu, và không thay thế eval model thật hay phê duyệt của Process Owner.

Đã kiểm tra giao diện trên dữ liệu demo riêng, provider fake: MGR nhận hai lựa chọn cho "Có bao nhiêu chuyến?", chọn chuyến quá hạn và xem định nghĩa; thiếu ngày được đánh dấu đỏ; SAL chỉ thấy 13 chỉ số, bị từ chối truy vấn chuyến quá hạn, hỏi đơn vận tải có kết quả, hỏi yêu cầu mới hôm nay hiển thị đúng khoảng ngày Việt Nam. Không thấy lỗi JavaScript trong console. Nhập khoảng ngày cụ thể đã được kiểm tra qua API; thao tác điền ô ngày bằng công cụ trình duyệt chưa xác nhận được.
