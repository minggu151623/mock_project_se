# Đối chiếu dịch vụ AI với 01_AI_Requirements.pdf

- **Ngày rà:** 03/12/2026, trên `main` tại commit `3f575f5`.
- **Cập nhật cùng ngày:** thêm phần AI5, đã merge vào `main` qua PR [#15](https://github.com/minggu151623/mock_project_se/pull/15): WAA-05 có dữ liệu 10 ngày, đã làm WAA-03 và WAA-01, WAA-02 dùng tool của Section 2 và 3, có hàm kiểm BR-15 dùng chung. File của Quang, Vũ, Huy, Vinh chỉ thêm mục khi thay đổi của AI5 đụng tới phần của họ.
- **Cập nhật 07/12/2026:** sửa luôn các mục còn thiếu của Vũ (OKA-04 theo quyền và BR-15, số liệu OKA-02, kiểm thử chéo đủ 13 tính năng), Huy (chạy nền tài liệu dài, `.env.example`), Quang (bộ nghiệm thu dự thảo 100 case và scorer SRI). Phần của Vinh đã xong qua PR #18. Chi tiết ở mục "Cập nhật 07/12/2026" cuối mỗi file.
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
  - Section 5: WAA-02, 04, 05, làm thêm WAA-01, WAA-03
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
| [AI1_Quang.md](AI1_Quang.md) | Quang | Đã có bộ nghiệm thu dự thảo 100 case và scorer SRI-01/03/04/05; cần chạy với Gemini và nhờ SAL duyệt. SRI-02 nằm trên nhánh AI1, chưa có PR |
| [AI2_Vu.md](AI2_Vu.md) | Vũ | Đã sửa OKA-04 (chỉ hiện bước có quyền, hủy đơn theo BR-15), số liệu OKA-02 top-3 20/20, kiểm thử chéo đủ 13 tính năng. Review thay đổi |
| [AI3_Huy.md](AI3_Huy.md) | Huy | Đã thêm chạy nền cho PDF dài và `ai_service/.env.example`. Còn chờ chốt 3 loại chứng từ chưa có tập đánh giá. Review thay đổi |
| [AI5_Minh.md](AI5_Minh.md) | Minh | Đã làm dữ liệu 10 ngày WAA-05, WAA-03, WAA-01, ghép tool vào WAA-02 và hàm BR-15 chung. Không còn mục tùy chọn |
| [AI6_Vinh.md](AI6_Vinh.md) | Vinh | Đã xong MAA-01, 02, 05 qua PR #18. Pilot 10 ngày MAA-02 vẫn là mô phỏng |

Mỗi file trích ý tương ứng trong SRS, mô tả hiện trạng và gợi ý cách làm. Chủ sở hữu tự quyết có làm hay không. Nếu bỏ, nên ghi lý do vào `ai_service/GAPS.md`.

Theo AI-NFR-09, trước go-live các tập đánh giá phải được Process Owner duyệt. Hiện tất cả các tập đều do nhóm tự soạn.
