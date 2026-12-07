# Vinh (AI6, Section 6): đối chiếu với 01_AI_Requirements.pdf

Rà ngày 03/12/2026, trên `main` tại commit `3f575f5`. Cách rà và phần tổng quan ở [README.md](README.md).

## Đã có

| Yêu cầu | Kết quả chạy demo |
|---|---|
| MAA-01 Hỏi dữ liệu | SAL hỏi đúng chỉ số. Câu mơ hồ trả `422` kèm danh sách chỉ số hỏi được (giao diện đã sửa ở PR #14) |
| MAA-02 Bản tin đầu ngày | MGR tạo được bản tin 7 mục |
| MAA-05 Chất lượng AI | MGR xem được lượt gọi theo tính năng. SAL bị chặn (`403`) |

## Thiếu bên trong yêu cầu bắt buộc

### MAA-02 Bản tin vận hành đầu ngày (`ai_service/analytics/bulletin.py`)

| SRS yêu cầu | Hiện trạng | Gợi ý |
|---|---|---|
| Tổng hợp lịch xe, chuyến/thuê sắp bắt đầu, lô chờ nhập/xuất, hồ sơ thiếu, khoản thu đến hạn, cảnh báo rủi ro và sự cố chưa đóng | Mới gom 4 nguồn: chuyến quá hạn, thuê xe quá hạn, đơn `CONFIRMED`, lô `WAITING_RECEIPT` | Thêm khoản thu đến hạn (`receivables_overdue` hoặc danh sách đơn còn nợ), sự cố `OPEN` trên chuyến, chuyến/thuê bắt đầu trong ngày. Có thể dùng lại cách đọc của WAA-05 trong `waa/reconcile.py` |
| Mỗi mục nêu rule/model tạo cảnh báo | Mục có `priority`, `owner`, `summary`, nhưng không có trường rule | Thêm `rule` vào `_item()`, ví dụ `TRIP_OVERDUE: committed_end < now` |
| MGR chọn phạm vi/ngưỡng | `POST /ai/analytics/bulletin/run` không nhận tham số | Thêm bộ lọc theo loại nguồn và mức ưu tiên tối thiểu |
| Nguồn chậm/lỗi thì nêu phần thiếu và thời điểm cập nhật gần nhất | Một nguồn lỗi (`AIUnavailable`) là cả bản tin hỏng | Đọc từng nguồn riêng; nguồn lỗi thì ghi vào `quality.missing_sources` và giữ thời điểm của bản tin trước |
| Nhóm theo owner | Ngoài chuyến (theo tài xế), các mục đều là "Chưa phân công" cho đến khi MGR giao | Chấp nhận được, nhưng có thể gán owner mặc định theo vai trò: lô cho WHS, đơn cho SAL, nợ cho FIN |

### MAA-05 Báo cáo chất lượng AI (`store.usage_summary`, `ai_web/src/pages/analytics/QualityReport.jsx`)

| SRS yêu cầu | Hiện trạng | Gợi ý |
|---|---|---|
| Cảnh báo khi model/index/prompt thay đổi chưa có eval | Chưa có | Bảng `component_versions` đã có cột `eval_report`. Cảnh báo khi bản đang ACTIVE có `eval_report` rỗng |
| Chất lượng theo use case **và phiên bản** | Chia theo tính năng và model, chưa chia theo phiên bản prompt | `llm_usage` chưa có cột prompt version. Có thể thêm cột này, hoặc lấy theo `ai_results.versions_json` |
| Latency | Hiện số lớn nhất (`MAX(latency_ms)`) | Thêm p95, vì AI-NFR-03 đặt ngưỡng theo p95 |
| Tách metric nghiệp vụ với metric model | Ngưỡng cảnh báo đang đặt cứng trong JSX | Nên đưa ngưỡng về backend hoặc cấu hình |

**Cập nhật MAA-05 (local, 03/12/2026):** endpoint `/ai/analytics/quality` cho ADM/MGR trả hai bảng riêng: lượt gọi model theo tính năng/model/prompt và phản hồi nghiệp vụ theo tính năng/prompt. Feedback được đếm từ từng sự kiện một lần, không nhân theo số model. Lượt gọi mới ghi `prompt_version` tại thời điểm gọi; bản cũ để NULL và hiện “Chưa ghi nhận”, không suy diễn từ phiên bản ACTIVE hiện tại. `init_db` thêm cột nullable cho AI DB cũ; cần Minh review thay đổi dùng chung ở `store.py`, `db.py`, `schema.sql`, `llm.py`. p95 dùng nearest-rank: phần tử thứ `ceil(0,95 × n)` sau khi sắp tăng dần. Ngưỡng nằm trong `Settings`/biến môi trường. Cảnh báo component PROMPT/MODEL/INDEX đang ACTIVE thiếu `eval_report` được trả riêng. Chưa kiểm chứng thủ công trên trình duyệt hoặc đối chiếu ngưỡng với Process Owner.

**Kiểm chứng sau MAA-05:** bộ AI 298/298, Core 190/190, `ai_web` build qua, `git diff --check` sạch. Test MAA-05 bao gồm dữ liệu rỗng, ADM/MGR được đọc, SAL bị chặn, p95, ngưỡng cảnh báo, feedback không cộng theo model và nâng cấp AI DB cũ. Chưa kiểm tra giao diện thủ công trên trình duyệt.

### MAA-01 Hỏi dữ liệu (`ai_service/analytics/query.py`)

| SRS yêu cầu | Hiện trạng | Gợi ý |
|---|---|---|
| Hiển thị định nghĩa metric | Chỉ hiện tên và mã chỉ số | Thêm mô tả ngắn cho từng chỉ số, ví dụ "chuyến có `committed_end` đã qua mà chưa hoàn tất" |
| Câu mơ hồ thì hỏi lại về thời gian, dịch vụ, trạng thái | Trả `MAA01_UNSUPPORTED` và danh sách chỉ số | Khi model trả nhiều ứng viên, gửi lại danh sách đó để người dùng chọn |
| Các câu ví dụ trong SRS ("đơn có nguy cơ trễ hôm nay", "nợ quá hạn trên 7 ngày", "xe có lịch liền nhau quá sát") | Chưa hỏi được, vì nhóm đã giới hạn ở các chỉ số dashboard | Nếu giữ giới hạn này, ghi vào `ai_service/GAPS.md`. "Nguy cơ trễ" cần Section 4 nên bỏ là hợp lý |

Các chỗ đã sửa ở màn MAA-01 được ghi trong `ai_service/GHI_CHU_SUA_MAA01_AI3.md`.

**Cập nhật triển khai MAA-01 (03/12/2026, local AI6):** đã thêm định nghĩa/phạm vi thời gian cho 20 chỉ số, danh mục theo quyền, lựa chọn làm rõ khi model trả nhiều ứng viên, và đánh dấu lỗi ngày trên giao diện. Giữ nguyên phạm vi dashboard; các câu ví dụ ngoài phạm vi được ghi tại `GAPS.md` #14. Định nghĩa chuyến quá hạn ghi rõ không tính UNASSIGNED. Chi tiết kiểm chứng tại `ai_eval/analytics/README.md`: 495 test qua; baseline fake 41/60, chưa đủ để kết luận đạt nghiệm thu model thật. Các mục MAA-02/MAA-05 bên trên chưa được sửa trong đợt này.

**Kết quả chấm Gemini thật sau sửa:** báo cáo `ai_eval/analytics/reports/maa01_20261203_183900.json` đạt 60/60 đúng chỉ số, bộ lọc và giá trị so với Core; không có failure. Tập nhãn vẫn cần Process Owner duyệt theo AI-NFR-09, và độ trễ p95 chưa được đo trong báo cáo này.

**MAA-02 đang triển khai (local, 03/12/2026):** đã tách quét theo nguồn và thêm `quality.sources`, `missing_sources`, rule/căn cứ trong `details`, bộ lọc MGR cho loại nguồn và ưu tiên, lịch xe, chuyến/thuê bắt đầu trong ngày, chuyến `UNASSIGNED` quá hạn, lô còn tồn đến hạn xuất, đơn còn phải thu đến hạn hôm nay/đã quá hạn. Owner mặc định dùng vai trò DSP/SAL/WHS/FIN. Các rule mới dùng mã mục có tiền tố để giữ riêng nhiều cảnh báo trên cùng hồ sơ mà không sửa schema chung. Các khoảng trống còn lại được ghi ở `GAPS.md`. Test 10 ngày là dữ liệu mô phỏng; chưa có pilot vận hành thực tế.

**Quyết định nghiệp vụ tiếp theo (03/12/2026):** gộp các sự cố `OPEN` thành một mục Critical/chuyến; chuyến `DELIVERED` thiếu bằng chứng giao hàng là Critical; lô có chứng từ `DRAFT` là High; chuyến chưa phân công còn ≤24 giờ đến hạn và thuê chưa giữ xe còn ≤24 giờ đến giờ bắt đầu là High. Giữ các mức ưu tiên hiện có. Đã triển khai bằng mục có mã `INC:`, `EVD:`, `DOC:`, `RISK:` nên cùng một hồ sơ có thể hiển thị nhiều rule mà không đổi schema. Các trường hợp hồ sơ thiếu/rủi ro khác chưa được định nghĩa.

**Kiểm chứng local:** test MAA-02 11/11 qua, gồm mô phỏng 10 ngày có nhãn 4 loại Critical/ngày, lỗi từng nguồn, quyền MGR/SAL và cập nhật mục có mã tiền tố. Bộ Core 190/190 qua; bộ AI trước khi thêm test API cuối cùng 295/295 qua (chạy với `PYTHONUTF8=1` trên Windows). `ai_web` build qua. Đây là kiểm chứng trên dữ liệu mock, không phải pilot vận hành thực tế; chưa kiểm tra thủ công giao diện trong trình duyệt.

### Định nghĩa "chuyến quá hạn" (phát hiện khi làm WAA-05, `GAPS.md` #13)

Core có hai cách đếm:
- cờ `overdue` của `/api/trips` tính cả chuyến `UNASSIGNED` đã qua giờ cam kết;
- chỉ số dashboard `trips_overdue` chỉ tính chuyến `ASSIGNED`, `PICKED_UP`, `IN_TRANSIT`.

MAA-01 và MAA-02 đang đọc chỉ số dashboard, nên số "chuyến quá hạn" có thể nhỏ hơn số của WAA-05. Gợi ý:
- ghi rõ định nghĩa này trong mô tả chỉ số của MAA-01 (khớp với mục "Hiển thị định nghĩa metric" ở trên);
- trong MAA-02, nêu thêm "chuyến chưa phân công đã quá hạn" như một mục riêng. Có thể dùng lại rule `TRIP_OVERDUE` của `waa/reconcile.py`.

Test `ai_service/tests/test_waa05_ten_days.py` cũng là ví dụ dựng 10 ngày dữ liệu trên core thật. Có thể dùng làm mẫu cho pilot 10 ngày của MAA-02 (dòng MAA-02 trong bảng dưới).

## Tập đánh giá

| Yêu cầu | SRS cần | Hiện có | Tình trạng |
|---|---|---|---|
| MAA-01 | ≥ 60 câu hỏi có expected result | `ai_eval/analytics/cases.jsonl`: 60 | Đạt |
| MAA-02 | Pilot 10 ngày, 100% mục critical xuất hiện | `ai_eval/analytics/bulletin_cases.jsonl`: 4 | **Thiếu** |
| MAA-05 | Không nêu số lượng | — | — |

## Mục "nếu còn thời gian" chưa làm

- MAA-03 Tóm tắt hiệu quả và nguyên nhân
- MAA-04 Tìm nguyên nhân sự cố và lỗi lặp
- PAD-04 Phát hiện bất thường giao dịch kho (thuộc Section 4, có thể bỏ cùng section)

## Cập nhật 07/12/2026

PR [#18](https://github.com/minggu151623/mock_project_se/pull/18) đã merge vào `main`: MAA-01 (định nghĩa chỉ số, làm rõ câu mơ hồ), MAA-02 (đủ nguồn, rule, bộ lọc, nguồn lỗi), MAA-05 (prompt version, p95, cảnh báo thiếu eval). Các bảng "Thiếu" ở trên đã được xử lý trong PR này. Pilot 10 ngày của MAA-02 hiện là mô phỏng trong test, chưa phải vận hành thật. Lần rà này không sửa thêm code của Vinh.
