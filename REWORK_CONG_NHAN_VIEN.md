# Cổng nhân viên Hợp Vận

## Phạm vi lần rework

Thiết kế lại giao diện của `frontend/` và `ai_web/`, giữ hệ thống API và cơ sở dữ liệu hiện có. Các thay đổi tải và lưu thông tin tra cứu khách hàng từ lần trước vẫn nằm trong bản làm việc này.

## Thay đổi chính

- Cổng nghiệp vụ có bàn làm việc theo vai trò, chỉ số lấy từ API, danh sách hồ sơ và các mục cần chú ý. Bỏ số liệu mẫu và ngày cố định ở trang tổng quan.
- Menu nghiệp vụ chia thành Kinh doanh, Vận hành, Tài chính, Báo cáo và Quản trị. Chỉ hiện nhóm được cấp quyền. Các mục con mở theo nhu cầu.
- Chặn hiển thị các trang quản trị khi vai trò không có quyền, kể cả truy cập bằng đường dẫn trực tiếp. Backend tiếp tục kiểm quyền độc lập.
- Báo cáo có bộ chọn nhóm chỉ số và mục xuất CSV thu gọn.
- Cổng AI đổi từ danh mục tính năng sang hộp công việc, gồm ngoại lệ theo đối soát hôm nay và đề xuất còn hạn chờ chính người đăng nhập xác nhận.
- Toàn bộ 14 công cụ AI được giữ, chia vào 5 nhóm nghiệp vụ. Công cụ mẫu nằm trong mục thu gọn.
- Các chỉ số AI không tự gọi model khi mở dashboard. Màn tổng quan chỉ đọc API hiện có. Lỗi tải danh sách được báo rõ, không xem là danh sách rỗng.
- Chọn một yêu cầu trên cổng nghiệp vụ có thể mở trợ lý với mã hồ sơ. Cổng AI tự đọc dữ liệu yêu cầu qua API, điền thông tin liên hệ và tạo nội dung từ dữ liệu dịch vụ hiện có. Nhân viên được sửa trước khi chạy AI.
- Mã chuyến, mã đơn và mã hồ sơ cũng được chuyển vào các công cụ tương ứng. URL chỉ chứa mã nghiệp vụ và tên công cụ, không chứa token tra cứu.
- Liên kết về cổng nghiệp vụ dùng chung cấu hình. Ngày hiển thị theo thứ tự ngày/tháng/năm và giờ Việt Nam.
- Có menu thu gọn trên điện thoại, điều hướng bằng bàn phím, phím Escape đóng menu và khôi phục focus. Giữ bố cục không tràn ngang ở 390px.

## Bản chạy thử

- Cổng nghiệp vụ mới tại `http://localhost:5175/app`.
- Trợ lý công việc mới tại `http://localhost:5185/`.
- Core API demo ở cổng 8775, AI API demo ở cổng 8810.
- Mật khẩu và khóa API không được chép vào tài liệu này.

Cấu hình liên kết hai cổng bằng `VITE_AI_WORKSPACE_URL` trong frontend nghiệp vụ và `VITE_CORE_PORTAL_URL` trong frontend AI. Backend AI vẫn là microservice riêng.

## Kiểm tra

```bash
node --test frontend/src/fe2/*.test.js frontend/src/staff/*.test.js frontend/src/public/*.test.js ai_web/src/workspace/*.test.js
npm --prefix frontend run build
npm --prefix ai_web run build
python -m pytest -q
```

Kết quả tại máy demo là 29 test JavaScript và 190 test backend qua. Đã thao tác trên Chrome với SAL, DSP, WHS, FIN, MGR và ADM, kiểm tra menu, chặn trang trái quyền, chuyển ngữ cảnh REQ-000030 sang AI, báo cáo, nút Back, menu mobile và chiều rộng 390px/1366px.

## Giới hạn còn lại

- Hai cổng vẫn là hai ứng dụng, có liên kết qua lại và dùng chung phiên đăng nhập ở môi trường localhost. Khi triển khai cần cấu hình đúng địa chỉ và cơ chế cookie/proxy của môi trường đó.
- Chưa thay đổi quy tắc, API nghiệp vụ hoặc logic model. Lỗi provider hay thiếu dữ liệu/template vẫn cần được xử lý ở phần tương ứng.
- Các form nghiệp vụ cũ được giữ. Đây là rework điều hướng, bàn làm việc, trình bày và các điểm nối hồ sơ, chưa phải triển khai thêm các thao tác nghiệp vụ đang thiếu từ trước.
- Cần bấm chạy đối soát để có dữ liệu kiểm tra mới. Màn tổng quan hiển thị các ngoại lệ đã ghi nhận, không tự tạo một lượt đối soát mới.
- Thay đổi đang ở máy local, chưa commit hoặc push.
