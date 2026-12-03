# Đối chiếu dịch vụ AI với 01_AI_Requirements.pdf

- **Ngày rà:** 03/12/2026, trên `main` tại commit `3f575f5`.
- **Cập nhật cùng ngày:** thêm phần AI5 trên nhánh `AI5` (PR [#15](https://github.com/minggu151623/mock_project_se/pull/15)): WAA-05 có dữ liệu 10 ngày, đã làm WAA-03 và WAA-01, WAA-02 dùng tool của Section 2 và 3, có hàm kiểm BR-15 dùng chung. File của Quang, Vũ, Huy, Vinh chỉ thêm mục khi thay đổi của AI5 đụng tới phần của họ.
- **Phạm vi:** Section 1, 2, 3, 5, 6. Section 4 (dự báo) nhóm đã bỏ vì chưa có dữ liệu lịch sử.
- **Cách rà:**
  - đọc code trong `ai_service/`, `ai_web/` và `ai_eval/`;
  - so với SRS và phân công trong `PHAN_CONG_NGAN_AI.md`;
  - chạy demo với `AI_LLM_PROVIDER=fake` và dữ liệu `backend.seed_be3_dev`.

## Kết luận chung

- **Yêu cầu bắt buộc đều đã có:**
  - Section 1: SRI-01, 03, 04, 05
  - Section 2: OKA-01, 02, 04, làm thêm OKA-03
  - Section 3: IDP-01, 02, 04
  - Section 5: WAA-02, 04, 05, làm thêm WAA-01, WAA-03 (nhánh `AI5`)
  - Section 6: MAA-01, 02, 05
- **Demo:**
  - 12 tính năng trả kết quả khi gọi bằng đúng vai trò.
  - Gọi sai vai trò thì bị chặn `403`; đã thử DSP gọi tiếp nhận yêu cầu và SAL xem báo cáo chất lượng.
  - Đăng nhập `mgr1` mở đủ 13 màn hình, không màn nào báo lỗi, không có lỗi JavaScript.
- **Còn thiếu:**
  - một số ý bên trong yêu cầu bắt buộc;
  - tập đánh giá chưa đủ cỡ SRS đòi hỏi;
  - các mục "nếu còn thời gian".

## File cho từng người

| File | Người | Việc cần xem nhiều nhất |
|---|---|---|
| [AI1_Quang.md](AI1_Quang.md) | Quang | Tập đánh giá SRI: hiện 12 case smoke, SRS cần 100 case (SRI-01) và 50 case (SRI-05). WAA-01 đã tách `analyze()` trong `intake.py` thành các hàm bước: review và giữ tên hàm |
| [AI2_Vu.md](AI2_Vu.md) | Vũ | OKA-04 vẫn liệt kê bước người dùng không có quyền; bước hủy đơn lệch với WAA-04. Đã có hàm `cancel_eligibility` để dùng chung. WAA-01, WAA-02 gọi `tra_cuu_quy_dinh`: giữ chữ ký |
| [AI3_Huy.md](AI3_Huy.md) | Huy | Phân tích chứng từ dài chưa chạy nền; demo cần `.env.example` cho Gemini và template. WAA-02 gọi `tom_tat_chung_tu`: giữ chữ ký |
| [AI5_Minh.md](AI5_Minh.md) | Minh | Đã làm dữ liệu 10 ngày WAA-05, WAA-03, WAA-01, ghép tool vào WAA-02 và hàm BR-15 chung (nhánh `AI5`). Không còn mục tùy chọn |
| [AI6_Vinh.md](AI6_Vinh.md) | Vinh | MAA-02 mới gom 4 nguồn; MAA-05 chưa cảnh báo khi phiên bản chưa có eval; định nghĩa "chuyến quá hạn" lệch giữa dashboard và `/api/trips` |

Mỗi file trích ý tương ứng trong SRS, mô tả hiện trạng và gợi ý cách làm. Chủ sở hữu tự quyết có làm hay không. Nếu bỏ, nên ghi lý do vào `ai_service/GAPS.md`.

Theo AI-NFR-09, trước go-live các tập đánh giá phải được Process Owner duyệt. Hiện tất cả các tập đều do nhóm tự soạn.
