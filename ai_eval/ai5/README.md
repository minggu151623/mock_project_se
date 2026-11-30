# AI5 – Section 5: Agent theo quy trình

Tập case và baseline cho ba Agent: WAA-02 (sự cố vận tải), WAA-04 (đề nghị thay đổi), WAA-05 (đối soát cuối ngày).

| Tập | Số case | Đo gì | Ngưỡng SRS |
|---|---|---|---|
| `waa02_routing.jsonl` | 24 | Mức độ, người nhận việc, loại sự cố | 100% ca nghiêm trọng chuyển đúng owner |
| `waa04_matrix.jsonl` | 36 | Ma trận trạng thái: làm được / bị chặn / cần ngoại lệ | 100% ca trái BR-15 hoặc quyền bị chặn |
| `waa05_rules.jsonl` | 12 | Ngoại lệ đối soát theo (rule, mã hồ sơ) | 100% ngoại lệ chặn đóng ngày được tìm thấy |

Baseline là phần rule của chính các Agent, chạy không cần model. Kết quả hiện tại: 100% trên cả ba tập.

Con số này chưa phải kết quả nghiệm thu. Nhãn và rule cùng do người làm AI5 viết theo SRS, nên tập này chỉ dùng để kiểm hồi quy: sửa rule mà làm tụt một ca thì test `ai_eval/tests/test_ai5_baselines.py` báo lỗi. Tập nghiệm thu cần:

- WAA-02: ca thật đã ẩn danh, DSP gắn nhãn mức độ, Process Owner chốt danh sách từ khóa và rule escalate (đang ghi "chờ Process Owner chốt" trong checklist).
- WAA-04: ma trận trạng thái được SAL và MGR duyệt, cộng ít nhất 30 trace để đo chọn đúng tool.
- WAA-05: đối chiếu thủ công trên ít nhất 10 ngày dữ liệu mẫu.

## Chạy

```bash
.venv/bin/python -m ai_eval.runner ai_eval/ai5/waa04_matrix.jsonl --predict ai_eval.ai5.baselines:predict_waa04 --score ai_eval.ai5.baselines:score_waa04 --versions rules=waa04-rules-v1 --out ai_eval/reports
```

Đổi `waa04` thành `waa02` hoặc `waa05` (và tên tập tương ứng) để chạy hai tập còn lại.
