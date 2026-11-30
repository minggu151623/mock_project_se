Các đầu việc chính – Stage 2: AI

AI là một dịch vụ riêng, chạy cạnh phần mềm Stage 1 và chỉ giao tiếp với phần mềm qua API có sẵn, bằng tài khoản đăng nhập của người dùng. Không sửa backend/, frontend/, tests/. Nhóm làm 5 trên 6 section của 01_AI_Requirements, tạm bỏ Section 4 (Dự báo) vì chưa có dữ liệu lịch sử.

Đã xong – Nền tảng chung - Minh
   * Gọi phần mềm qua API (timeout, thử lại có giới hạn, ngắt khi phần mềm lỗi liên tục), đăng nhập bằng phiên của phần mềm, model Gemini 3.5 Flash-Lite, che dữ liệu cá nhân trước khi gửi model.
   * Kết quả AI có phiên bản, feedback Chấp nhận/Sửa/Từ chối, đề xuất ghi chờ người có quyền xác nhận, bật/tắt từng tính năng, Agent runtime, khung đánh giá, cổng ai_web. CI chặn nhánh AI sửa phần mềm. Đã merge vào main.

Phân công theo section (làm song song)

1. AI1 – Section 1: Tiếp nhận và hiểu yêu cầu khách hàng - (Quang)
   * SRI-01 chuẩn hóa nội dung yêu cầu, SRI-03 phân loại dịch vụ, ý định và ưu tiên, SRI-04 trích xuất thông tin, SRI-05 câu hỏi làm rõ và tóm tắt bàn giao. Nếu còn thời gian: SRI-02 phát hiện yêu cầu trùng.
   * Section duy nhất được ghi vào phần mềm, qua 2 API có sẵn: tạo yêu cầu nội bộ và ghi phần làm rõ, sau khi SAL xác nhận.

2. AI2 – Section 2: Trợ lý tri thức nghiệp vụ - (Vũ)
   * Nạp tài liệu và lập chỉ mục; OKA-01 hỏi đáp theo vai trò có trích dẫn, OKA-02 tìm biểu mẫu theo tình huống, OKA-04 trợ lý theo ngữ cảnh hồ sơ. Nếu còn thời gian: OKA-03.
   * Kiểm thử chéo cho cả nhóm: truy cập trái vai trò và prompt injection. Tài liệu nghiệp vụ đặt vào business_documents/, bổ sung sau.

3. AI3 – Section 3: Xử lý chứng từ thông minh - (Huy)
   * IDP-01 phân loại và trích xuất chứng từ, IDP-02 kiểm tra đầy đủ và nhất quán, IDP-04 tóm tắt chứng từ và sự cố. Nếu còn thời gian: IDP-03.
   * Chỉ đọc phần mềm; không tạo phiếu kho, khoản thu hay bằng chứng hoàn thành.

4. AI5 – Section 5: Trợ lý và Agent theo quy trình - Minh
   * WAA-05 đối soát cuối ngày, WAA-02 hỗ trợ xử lý sự cố vận tải, WAA-04 phân tích đề nghị thay đổi. Nếu còn thời gian: WAA-01 (cùng AI1), WAA-03.
   * Giữ nền tảng chung: review PR sửa module nền tảng, quản lý danh sách API mà AI được phép ghi.

5. AI6 – Section 6: Phân tích và báo cáo điều hành - (Vinh)
   * MAA-01 hỏi dữ liệu bằng ngôn ngữ tự nhiên trên các chỉ số dashboard có sẵn, MAA-02 bản tin vận hành đầu ngày, MAA-05 báo cáo chất lượng AI. Nếu còn thời gian: MAA-03, MAA-04, PAD-04.
   * Không chạy SQL vào DB của phần mềm; mọi con số lấy từ API dashboard và API danh sách.

6. Việc chung - Cả nhóm
   * Mỗi section chuẩn bị tập case đánh giá và baseline trước, rồi làm dịch vụ và màn hình. AI1, AI2, AI3 cung cấp tool sớm để AI5 ghép vào Agent.
   * Làm trên nhánh của mình, mở PR vào main; mô tả PR ghi các yêu cầu đã làm và kết quả đánh giá. AI chỉ đề xuất, không tự chốt giá, duyệt phụ phí, hủy đơn hay ghi nhận thu tiền. Không commit API key Gemini; đặt trong file .env.
