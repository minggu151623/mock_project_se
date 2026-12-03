# Ghi chú sau buổi chạy thử demo AI (03/12/2026)

Gửi Vinh (AI6) và Huy (AI3).

Demo chạy trên `main` sau khi đã merge PR #11, #12 và #13, với `AI_LLM_PROVIDER=fake` và dữ liệu từ `backend.seed_be3_dev`. Ghi chú này nói rõ phần nào đã được sửa trong code của hai bạn, và phần nào chỉ là cấu hình.

## 1. Vinh: màn MAA-01 "Hỏi số liệu vận hành"

Backend `ai_service/analytics/query.py` chạy đúng và **không bị sửa**. Chỉ sửa một file: `ai_web/src/pages/analytics/AnalyticsQuery.jsx`.

| # | Lỗi | Cách tái hiện | Đã sửa thế nào |
|---|---|---|---|
| 1 | Câu ví dụ trong ô nhập là "Có bao nhiêu chuyến quá hạn?" (`trips_overdue`). Backend chỉ cho hỏi các chỉ số có trong dashboard của vai trò, mà SAL không có chỉ số này. | Đăng nhập `sal1` và gõ đúng câu ví dụ. Kết quả: lỗi `MAA01_UNSUPPORTED`. | Câu ví dụ được lấy từ chỉ số đầu tiên **không theo kỳ** trong dashboard của tài khoản, nên hỏi được ngay mà không cần chọn ngày. |
| 2 | Không cho biết tài khoản hỏi được chỉ số nào. Khi báo lỗi, backend có gửi kèm `details.available_metrics` nhưng giao diện không hiện. | Hỏi một câu không khớp chỉ số nào: người dùng chỉ thấy "Hãy hỏi rõ hơn". | Khi mở màn hình, giao diện gọi `GET /api/fe2/dashboard`, chính nguồn mà backend MAA-01 dùng để lọc chỉ số, rồi hiện danh sách "Chỉ số bạn hỏi được" dạng nút. Bấm một nút sẽ điền sẵn câu hỏi. Chỉ số theo kỳ có thêm chữ "(theo kỳ)". Khi gặp lỗi có `available_metrics`, giao diện hiện thêm dòng "Các chỉ số tài khoản của bạn hỏi được: …" bằng tên tiếng Việt. Nếu gọi dashboard lỗi thì màn hình vẫn dùng được, chỉ không có danh sách. |
| 3 | Câu báo lỗi hiện hai lần. `FallbackNotice` đã in `error.message`, rồi một thẻ `<p role="alert">` ngay bên dưới lại in thêm lần nữa. | Gây ra bất kỳ lỗi nào khác lỗi fallback. | Bỏ thẻ `<p>` bị trùng. `FallbackNotice` vẫn hiện câu báo lỗi và mã lỗi. |
| 4 | "Thời điểm tra cứu" in chuỗi UTC thô, ví dụ `2026-12-03T07:18:59Z`. | Hỏi một chỉ số hợp lệ. | Định dạng theo `vi-VN`, múi giờ `Asia/Ho_Chi_Minh`, giống `DailyReconcile.jsx`. Ví dụ trên hiện thành `14:18:59 3/12/2026`. |

**Đã kiểm tra:**
- `npx vite build` qua.
- Toàn bộ test AI và test core qua.
- Thử trên demo với tài khoản `sal1`:
  - danh sách 13 chỉ số của SAL hiện đúng;
  - bấm "Đơn đang thực hiện" rồi bấm "Hỏi" thì ra kết quả, giờ hiện theo giờ Việt Nam;
  - hỏi "Có bao nhiêu chuyến quá hạn?" thì câu báo lỗi chỉ hiện một lần, kèm danh sách chỉ số hỏi được.

**Gợi ý, chưa làm (Vinh tự quyết):**
- `details.available_metrics` hiện chỉ có mã chỉ số, như `orders_in_progress`. Nếu backend trả thêm tên hiển thị, giao diện sẽ không phải gọi dashboard để tra tên.
- Khi chỉ số theo kỳ thiếu ngày, backend trả `details.fields = ["start", "end"]`, nhưng giao diện chưa tô đỏ hai ô ngày như quy ước trong AGENTS.md (mục 6).
- `MorningBulletin.jsx` (`formatTime`) cũng đổi giờ mà không ghi múi giờ. Hiện vẫn đúng vì máy người dùng ở Việt Nam, nhưng nên thêm `timeZone: 'Asia/Ho_Chi_Minh'` cho thống nhất.

## 2. Huy: AI3 "Chứng từ thông minh"

**Không sửa code AI3.** Lúc chạy demo, màn AI3 không trích xuất được dữ liệu. Nguyên nhân là thiếu cấu hình, không phải lỗi code:

1. **Chưa có model đọc ảnh/PDF.** Với `AI_LLM_PROVIDER=fake`, `fake_handler` trong `ai_service/documents/processing.py` cố ý trả về `document_type = "UNKNOWN"`, không có trường nào, kèm dòng "Chưa bật model đọc ảnh/PDF". Cách này đúng: provider giả không được giả vờ đã đọc được tệp. Muốn trích xuất thật thì chạy Gemini theo `ai_service/README.md`:
   - cài `ai_service/requirements-gemini.txt`;
   - đặt `AI_LLM_PROVIDER=gemini`;
   - đặt `AI_GEMINI_API_KEY` trong `.env` (không commit key).
2. **Chưa có template ACTIVE.** Mặc định `AI_IDP_TEMPLATES_JSON` để trống, nên phần kiểm tra luôn trả `completeness = "PROFILE_NOT_CONFIGURED"`. Muốn có kết luận đủ/thiếu trường thì phải cấu hình ít nhất một template cho loại chứng từ cần demo. Ví dụ theo đúng định dạng mà `documents/config.py` chấp nhận:

   ```bash
   AI_IDP_TEMPLATES_JSON='{"INVOICE": {"template_id": "INV-STD", "version": "1", "status": "ACTIVE",
     "effective_from": "2026-01-01", "access_scope": ["SAL", "FIN"],
     "required_fields": ["invoice_number", "amount_vnd"], "blocking_fields": ["invoice_number"],
     "warning_fields": [], "optional_fields": ["payment_method"], "amount_tolerance_vnd": 1000}}'
   ```

**Gợi ý cho Huy:**
- Nên thêm vào README một bộ template mẫu cho demo, hoặc một file `.env.example`, để người chạy thử không gặp `PROFILE_NOT_CONFIGURED` mà không hiểu vì sao.
- Khi chạy với provider `fake`, có thể ghi rõ trên màn hình rằng AI3 cần Gemini mới đọc được tệp.
