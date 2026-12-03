# Minh (AI5, Section 5): đối chiếu với 01_AI_Requirements.pdf

Rà ngày 03/12/2026, trên `main` tại commit `3f575f5`. Cách rà và phần tổng quan ở [README.md](README.md).

**Cập nhật cùng ngày:** phần AI5 dưới đây đã làm xong trên nhánh `AI5`, chờ PR vào `main`. Trên nhánh này, toàn bộ test qua (AI 271 qua, 1 skip; core 190) và guard báo không đổi file Stage 1.

## Đã có

| Yêu cầu | Kết quả chạy demo |
|---|---|
| WAA-05 Đối soát cuối ngày | FIN chạy được đối soát, có danh sách issue |
| WAA-02 Hỗ trợ xử lý sự cố | DSP nhập mô tả xe chết máy thì nhận ra BREAKDOWN và DELAY; checklist có trích dẫn TRN-05, BR-09 |
| WAA-04 Phân tích đề nghị thay đổi | SAL nhận được kết quả, lưu đủ version model, prompt và rules (PR #13) |
| **WAA-03 Phân luồng khiếu nại (mới, nhánh `AI5`)** | SAL dán khiếu nại về hóa đơn kèm mã đơn: chuyển FIN → MGR, gắn cờ "cần MGR review" vì khách đòi hoàn tiền, có mốc thời gian lấy từ đơn và phản hồi nháp |

Không thấy thiếu ý chức năng nào so với SRS.

## Đã làm thêm trên nhánh `AI5`

1. **WAA-05: đối chiếu 10 ngày dữ liệu mẫu.**
   - `ai_eval/ai5/waa05_days.jsonl`: 10 ngày (01–10/12/2026), nhãn ghi tay theo sự kiện từng ngày.
   - `ai_service/tests/test_waa05_ten_days.py` dựng đúng các sự kiện đó trên core thật và mỗi ngày chạy đối soát hai lần.
   - Kết quả: 10/10 ngày khớp nhãn, 28 ngoại lệ (14 mục chặn đóng ngày), phủ 14/20 rule. Số liệu khớp dashboard, chạy lại không tạo trùng.
   - Phát hiện core có hai định nghĩa "chuyến quá hạn", đã ghi vào `ai_service/GAPS.md` #13 (xem `AI6_Vinh.md`).
2. **Hàm kiểm BR-15 dùng chung:** `ai_service/waa/change.py` → `cancel_eligibility(order)`.
   - Kết quả luôn giống ma trận của WAA-04, có test đối chiếu.
   - Dành cho OKA-04 của Vũ, xem `AI2_Vu.md`.
3. **WAA-03 Tiếp nhận và phân luồng khiếu nại** (mục "nếu còn thời gian").
   - Code: `ai_service/waa/complaint.py`. API: `POST /ai/waa/complaints/analyze`. Màn: `ai_web/src/pages/ComplaintTriage.jsx`. Vai trò: SAL, MGR.
   - Chủ đề, bộ phận nhận việc, mức khẩn và cờ MGR review tính bằng rule. Model chỉ được nâng mức, không hạ.
   - Bồi thường, pháp lý và dữ liệu cá nhân luôn cần MGR review.
   - Lời lẽ của khách chỉ đổi gợi ý giọng phản hồi, không đổi mức khẩn hay bộ phận.
   - Phản hồi nháp bị lọc cam kết, số tiền và số không có nguồn. Hệ thống không tự gửi.
   - Có 20 test trong `ai_service/tests/test_waa03_complaint.py`.

## Điểm cần phối hợp

- **WAA-04 và OKA-04 kết luận khác nhau về hủy đơn.** Đã có hàm dùng chung `cancel_eligibility`. Việc còn lại là Vũ gọi hàm này trong OKA-04, xem `AI2_Vu.md`.
- **WAA-01 cần thống nhất với Quang** trước khi sửa `ai_service/intake.py`, xem mục cuối và `AI1_Quang.md`.
- **Nền tảng chung.** Theo phân công, Minh review PR sửa module nền tảng. Các gợi ý cho MAA-05 (cảnh báo khi phiên bản chưa có eval, chia số liệu theo prompt version) sẽ đụng `store.py` và `llm_usage` trong `schema.sql`, xem `AI6_Vinh.md`.
- **Lỗi nhỏ còn trong WAA-02 (của Minh).**
  - Trace của `incident.py` dùng khóa `mã chuyến#thời điểm`. Hai lần phân tích cùng chuyến ở đúng cùng một thời điểm sẽ dùng chung trace.
  - WAA-03 đã dùng mã ngẫu nhiên nên không bị. Với đồng hồ thật thì WAA-02 rất khó gặp lỗi này, nhưng nên sửa theo cách của WAA-03.

## Tập đánh giá

| Yêu cầu | SRS cần | Hiện có | Tình trạng |
|---|---|---|---|
| WAA-02 | 100% case nghiêm trọng chuyển đúng owner; ≥ 90% checklist đủ bước | `ai_eval/ai5/waa02_routing.jsonl`: 24 | Có |
| WAA-03 | Không nêu ngưỡng (tính năng tùy chọn) | `ai_eval/ai5/waa03_routing.jsonl`: 33 | Có (nhánh `AI5`). Ca khẩn 10/10, ca cần MGR review không sót, 0 phản hồi vi phạm, bộ phận đúng 31/33 |
| WAA-04 | 100% case trái BR-15 hoặc sai quyền bị chặn | `ai_eval/ai5/waa04_matrix.jsonl`: 36 | Có |
| WAA-05 | Đối chiếu thủ công trên ≥ 10 ngày dữ liệu mẫu | `waa05_rules.jsonl`: 12 case rule; `waa05_days.jsonl`: 10 ngày | Có (nhánh `AI5`) |

Hai ca WAA-03 bị sai đều là câu không dấu mà rule từ khóa không nhận ra. Hai ca này được giữ nguyên để thấy giới hạn của rule.

Các tập trên đều do người làm AI5 tự soạn. Theo AI-NFR-09, trước go-live cần Process Owner duyệt:
- danh sách từ khóa và rule leo thang của WAA-02, WAA-03;
- quy trình xử lý khiếu nại, hiện chưa có trong `business_documents/`.

## Mục "nếu còn thời gian" chưa làm

- **WAA-01 Agent hoàn thiện yêu cầu** (làm cùng Quang).
  - `intake.py` đã có phần lớn chuỗi, nhưng chưa chạy qua `agent/runtime.py`.
  - Còn thiếu bước kiểm tra trùng và bước tra policy/SOP.
  - Minh sẵn sàng làm, nhưng cần Quang đồng ý vì phải sửa `intake.py`. Đề xuất cách làm ở `AI1_Quang.md`.
