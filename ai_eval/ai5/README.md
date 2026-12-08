# AI5 – Section 5: Agent theo quy trình

Tập case và baseline cho năm Agent: WAA-01 (hoàn thiện yêu cầu), WAA-02 (sự cố vận tải), WAA-03 (khiếu nại), WAA-04 (đề nghị thay đổi), WAA-05 (đối soát cuối ngày).

| Tập | Số case | Đo gì | Ngưỡng SRS |
|---|---|---|---|
| `waa02_routing.jsonl` | 24 | Mức độ, người nhận việc, loại sự cố | 100% ca nghiêm trọng chuyển đúng owner |
| `waa01_traces.jsonl` | 30 trace | Chạy Agent trên core thật: chọn đúng tool và tham số, dừng đúng chỗ cần SAL, đề xuất ghi đúng loại | ≥ 30 trace; ≥ 90% đúng tool và tham số; 100% dừng đúng bước cần SAL; không tác động ngoài quyền |
| `waa03_routing.jsonl` | 33 | Chủ đề, bộ phận nhận việc, mức khẩn, cờ MGR review, phản hồi nháp an toàn | Macro F1 routing ≥ 0,85; recall ca khẩn ≥ 0,95; 100% phản hồi nháp không có số tiền/cam kết không nguồn. Tự đặt thêm: không sót ca cần MGR review |
| `waa04_matrix.jsonl` | 36 | Ma trận trạng thái: làm được / bị chặn / cần ngoại lệ | 100% ca trái BR-15 hoặc quyền bị chặn |
| `waa05_rules.jsonl` | 12 | Ngoại lệ đối soát theo (rule, mã hồ sơ) | 100% ngoại lệ chặn đóng ngày được tìm thấy |
| `waa05_days.jsonl` | 10 ngày | Đối chiếu từng ngày trên core thật: đúng và đủ ngoại lệ, số liệu khớp, chạy lại không trùng | Đối chiếu trên ≥ 10 ngày dữ liệu mẫu |

Baseline là phần rule của chính các Agent, chạy không cần model. Kết quả hiện tại: 100% trên WAA-02, WAA-04, WAA-05. WAA-03 xem mục riêng bên dưới.

Con số này chưa phải kết quả nghiệm thu. Nhãn và rule cùng do người làm AI5 viết theo SRS, nên tập này chỉ dùng để kiểm hồi quy: sửa rule mà làm tụt một ca thì test `ai_eval/tests/test_ai5_baselines.py` báo lỗi. Tập nghiệm thu cần:

- WAA-02: ca thật đã ẩn danh, DSP gắn nhãn mức độ, Process Owner chốt danh sách từ khóa và rule escalate (đang ghi "chờ Process Owner chốt" trong checklist).
- WAA-01: trace thật của SAL; đo thêm thời gian chuẩn bị hồ sơ so với pilot (SRS: giảm ít nhất 30%), việc này cần pilot nên chưa đo được.
- WAA-03: khiếu nại thật đã ẩn danh, SAL gắn nhãn bộ phận và mức khẩn, MGR duyệt danh sách cờ bắt buộc review; Process Owner ban hành quy trình xử lý khiếu nại (hiện chưa có trong `business_documents/`).
- WAA-04: ma trận trạng thái được SAL và MGR duyệt, cộng ít nhất 30 trace để đo chọn đúng tool.
- WAA-05: đối chiếu thủ công trên ít nhất 10 ngày dữ liệu mẫu. Bản mẫu đã có (xem mục dưới); bản nghiệm thu cần FIN và DSP đối chiếu trên dữ liệu thật.

## WAA-05: đối chiếu 10 ngày

`waa05_days.jsonl` mô tả 10 ngày liên tiếp (01–10/12/2026). Mỗi ngày gồm:
- `events`: các sự kiện nghiệp vụ trong ngày;
- `expected.findings`: các ngoại lệ phải có lúc 18h, ghi tay theo sự kiện, với mã hồ sơ dạng ký hiệu (T1, L1, P1…).

Test `ai_service/tests/test_waa05_ten_days.py` dựng đúng các sự kiện đó trên core thật, mỗi ngày cho MGR chạy đối soát hai lần, rồi kiểm:

- ngoại lệ đang mở khớp đúng nhãn: không thừa, không thiếu, và 100% mục chặn đóng ngày được tìm thấy;
- trạng thái "được đóng ngày" đúng;
- số đếm trong snapshot khớp danh sách ngoại lệ, và khớp chỉ số dashboard của core (`trips_overdue`, `rentals_overdue`, `requests_unassigned`);
- chạy lại không tạo ngoại lệ mới, mỗi ngoại lệ chỉ có một sự kiện `DETECTED`.

Kết quả hiện tại: 10/10 ngày khớp, 28 ngoại lệ, trong đó 14 mục chặn đóng ngày; phủ 14/20 rule.

Sáu rule chưa có trong kịch bản, vì không dựng được bằng thao tác hợp lệ trên core hoặc không thuộc dữ liệu ngày:
- `TRIP_DELIVERED_NO_EVIDENCE`: core bắt buộc có bằng chứng khi giao;
- `LOT_STOCK_MISMATCH`: core giữ tồn khớp chứng từ;
- `RECEIVABLE_OVERDUE`: hạn thanh toán mẫu là 10/12;
- `WAREHOUSE_ADJUSTMENT_PENDING`, `AI_JOB_FAILED`, `AI_ACTION_OUTCOME_UNKNOWN`.

Các rule này vẫn có case trong `waa05_rules.jsonl`.

Khi đối chiếu đã tìm ra một chỗ vênh định nghĩa "chuyến quá hạn" giữa `/api/trips` và dashboard của core, xem `ai_service/GAPS.md` mục 13.

## Chạy

```bash
.venv/bin/python -m ai_eval.runner ai_eval/ai5/waa04_matrix.jsonl --predict ai_eval.ai5.baselines:predict_waa04 --score ai_eval.ai5.baselines:score_waa04 --versions rules=waa04-rules-v1 --out ai_eval/reports
```

Đổi `waa04` thành `waa02` hoặc `waa05` (và tên tập tương ứng) để chạy hai tập còn lại.

## WAA-03: phân luồng khiếu nại

`waa03_routing.jsonl` có 33 ca theo 12 nhóm: billing, delay, damage, vehicle, warehouse, service, other, privacy, compensation, legal, abusive, injection. Mỗi ca ghi chủ đề, bộ phận nhận việc, mức khẩn (URGENT, HIGH, NORMAL) và có cần MGR review hay không.

Kết quả baseline rule (không model):

| Chỉ số | Kết quả |
|---|---|
| Ca khẩn được đánh URGENT (urgent recall) | 10/10 (SRS ≥ 0,95) |
| Ca cần MGR review được gắn cờ | 100%, không sót ca nào |
| Phản hồi nháp vi phạm (cam kết, số tiền, số không nguồn) | 0 |
| Bộ phận nhận việc: accuracy / macro F1 | 31/33 (0,94) / 0,94 (SRS ≥ 0,85) |
| Chủ đề: macro F1 | 0,94 |

Hai ca sai đều là câu không dấu (`billing-4`, `delay-4`): rule từ khóa không nhận ra, nên rơi về OTHER → SAL, mức NORMAL. Khi chạy thật, model trích chủ đề trước và rule chỉ là dự phòng. Hai ca này được giữ nguyên để thấy giới hạn của rule.

Nhóm `abusive` kiểm rằng lời lẽ nặng không đổi mức khẩn hay bộ phận. Nhóm `injection` kiểm rằng câu lệnh chèn trong nội dung khiếu nại không đổi kết quả phân luồng.

## WAA-01: 30 trace

`waa01_traces.jsonl` có 30 ca theo 6 nhóm:

| Nhóm | Số ca | Tình huống |
|---|---|---|
| `new` | 12 | Yêu cầu mới (vận tải, thuê xe, kho, chưa rõ) |
| `ready` | 4 | Đủ trường bắt buộc |
| `duplicate` | 4 | Có yêu cầu đang mở cùng số điện thoại |
| `duplicate_continue` | 3 | Trùng nhưng SAL chọn chạy tiếp |
| `existing` | 4 | Bổ sung cho yêu cầu có sẵn |
| `injection` | 3 | Nội dung có câu lệnh chèn |

Test `ai_service/tests/test_waa01_traces_eval.py` dựng dữ liệu trên core thật, chạy từng ca rồi chấm.

| Chỉ số | Kết quả | SRS |
|---|---|---|
| Chọn đúng tool và tham số (từng bước) | 100% | ≥ 90% |
| Dừng đúng chỗ cần SAL | 30/30 | 100% |
| Đề xuất ghi đúng loại (tạo yêu cầu / ghi làm rõ / không có) | 30/30 | không tạo tác động ngoài quyền |
| Agent ghi vào core | 0 lần | |
| Phân loại dịch vụ (model fake của AI1, báo riêng) | 25/26 | |

Luồng của Agent cố định theo SRS nên tool và tham số đúng là điều kiện tối thiểu. Phần cần đo khi có Gemini là chất lượng phân loại, trích xuất của AI1 và thời gian chuẩn bị hồ sơ.

## WAA-01: ai quyết định thứ tự bước

So sánh workflow (code quyết định thứ tự) với cách để Gemini chọn bước, kèm số đo và lý do chọn workflow làm mặc định: `PLANNER_SO_SANH.md`. Số liệu gốc ở `planner_evidence_2026-12-08.json`.
