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
