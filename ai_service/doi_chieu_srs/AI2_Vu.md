# Vũ (AI2, Section 2): đối chiếu với 01_AI_Requirements.pdf

Rà ngày 03/12/2026, trên `main` tại commit `3f575f5`. Cách rà và phần tổng quan ở [README.md](README.md).

## Đã có

| Yêu cầu | Kết quả chạy demo |
|---|---|
| OKA-01 Hỏi đáp có trích dẫn | FIN hỏi được, có 3 trích dẫn. Câu ngoài tài liệu (SAL) trả "chưa đủ căn cứ" |
| OKA-02 Tìm biểu mẫu | DSP mô tả xe hỏng giữa đường thì được đề xuất TPL-TRN-001 bản 1.1 ACTIVE |
| OKA-03 So sánh phiên bản (làm thêm) | MGR liệt kê được 39 tài liệu để so sánh |
| OKA-04 Trợ lý theo hồ sơ | SAL nhận được checklist kèm `rule_ref` và trích dẫn |

Các ý đã đạt khác:
- trả `STALE_RECORD_VERSION` khi hồ sơ đổi sau lúc mở màn hình;
- trích dẫn có mã, phiên bản và mục;
- index mới chỉ kích hoạt sau khi chạy eval (`activate_index_with_eval`).

## Thiếu bên trong yêu cầu bắt buộc

### OKA-04 Trợ lý theo ngữ cảnh hồ sơ (`ai_service/knowledge/context_assistant.py`)

| SRS yêu cầu | Hiện trạng | Gợi ý |
|---|---|---|
| "Chỉ cung cấp checklist và liên kết thao tác mà người dùng có quyền" | Checklist vẫn liệt kê bước của vai trò khác, gắn `can_current_user_execute: false`. Ví dụ SAL thấy bước "Hủy đơn" (chỉ MGR làm được) | Ẩn các bước đó, hoặc tách thành nhóm "cần người khác thực hiện" |
| Checklist không đề xuất chuyển trạng thái trái SRS | Bước "Hủy đơn (nếu đủ điều kiện BR-15)" hiện cả khi đơn đã bị chặn hủy. Với cùng một đơn, WAA-04 lại kết luận hủy bị chặn | Gọi hàm dùng chung `cancel_eligibility` mà Minh đã thêm (xem mục dưới) |

### Cách dùng hàm kiểm BR-15 chung (Minh thêm, đã có trên `main`)

Minh đã thêm `cancel_eligibility(order)` trong `ai_service/waa/change.py`. Kết quả luôn giống WAA-04, có test đối chiếu trong `ai_service/tests/test_waa04_change.py`.

```python
from ai_service.waa.change import cancel_eligibility

order = core.get(f"/api/sales/orders/{order_code}", token)  # chi tiết đơn, đọc bằng token người dùng
check = cancel_eligibility(order)
# check = {"can_cancel": False, "decision": "BLOCKED", "decision_label": "...",
#          "reasons": ["Đơn đã có khoản thu hiệu lực ..."], "rules": ["BR-15", "BR-13"],
#          "approver_role": "MGR", "rule_version": "..."}
```

Gợi ý cho checklist OKA-04:
- `can_cancel` là `False`: bỏ bước "Hủy đơn", thay bằng một dòng nêu `reasons` và `rules` (ví dụ "Không hủy được: đơn đã có khoản thu, xem BR-15").
- `can_cancel` là `True` nhưng người dùng không phải MGR: đưa bước hủy vào nhóm "cần MGR thực hiện", vì `approver_role` là `MGR`. Như vậy cũng khớp ý "chỉ hiện bước người dùng có quyền" ở dòng trên.

Hàm chỉ đọc dữ liệu đơn truyền vào và không gọi core, nên dùng được trong cả tool của agent lẫn code thường.

## Tập đánh giá

| Yêu cầu | SRS cần | Hiện có | Tình trạng |
|---|---|---|---|
| OKA-01 | ≥ 80 câu hỏi, có câu không trả lời được; Recall@5 ≥ 0,90 | `ai_eval/knowledge/cases.jsonl`: 98 | Đạt về số lượng |
| OKA-02 | Top-3 chứa đúng template/SOP ≥ 95% | Chung tập trên | Cần tách số liệu riêng cho OKA-02 nếu chưa có |

## Mục "nếu còn thời gian"

Đã làm OKA-03, không còn mục nào.

## Việc chung được giao

Theo `PHAN_CONG_NGAN_AI.md`, Vũ kiểm thử chéo cho cả nhóm: truy cập trái vai trò và prompt injection. Lần rà này chỉ thử vài trường hợp chặn vai trò và chưa xem bộ test injection, nên chưa kết luận được phần này.

## Thay đổi của AI5 dùng tool của Vũ

Trên `main` (PR [#15](https://github.com/minggu151623/mock_project_se/pull/15)), hai Agent gọi `tra_cuu_quy_dinh(ctx, TraCuuQuyDinhIn(query, doc_types, top_k))` trong `ai_service/knowledge/tools.py`:

| Agent | Gọi để | Tham số |
|---|---|---|
| WAA-01 Hoàn thiện yêu cầu | Tra quy trình tiếp nhận theo loại dịch vụ | `doc_types=["POL", "SOP"]`, `top_k=3` |
| WAA-02 Hỗ trợ sự cố | Lấy đoạn SOP theo loại sự cố | `doc_types=["SOP", "POL", "TPL"]`, `top_k=3` |

Các khóa hai Agent đọc từ kết quả:
- `citations` và `sources`;
- trong `items`: WAA-01 đọc `doc_code`, `title`, `version`, `section_title`; WAA-02 đọc `doc_code`, `version`, `section_title`, `excerpt`.

Nếu Vũ đổi tên khóa hoặc chữ ký hàm, chạy thêm `pytest ai_service/tests/test_waa01_* ai_service/tests/test_waa02_incident.py`.

Khi tool lỗi: WAA-01 chuyển sang đọc tài liệu theo mã cố định, còn WAA-02 ghi `UNAVAILABLE` và chạy tiếp. Lỗi của tool không làm hỏng hai Agent, nhưng kết quả sẽ mất phần trích dẫn.

**Gợi ý về xếp hạng:** khi demo WAA-02 với sự cố xe chết máy trên chuyến vận tải, kết quả top 3 có cả `TPL-RNT-001` (biên bản thuê xe). Có thể đưa case này vào tập đánh giá OKA-02.

## Cập nhật 07/12/2026: đã sửa các mục còn thiếu

| Mục | Đã làm | Kiểm chứng |
|---|---|---|
| OKA-04 chỉ hiện bước người dùng có quyền | `checklist` chỉ còn bước vai trò hiện tại làm được; bước của vai trò khác chuyển sang `other_role_steps` (giao diện ghi "Cần người khác thực hiện"). Hàm `split_by_permission` trong `context_assistant.py` | `test_oka04_checklist_only_shows_permitted_steps_and_follows_br15` |
| OKA-04 bước hủy đơn khớp WAA-04 | Bước "Hủy đơn" chỉ hiện khi `cancel_eligibility(order)["can_cancel"]`; bị chặn thì thêm cảnh báo "Không hủy được bằng thao tác chuẩn: …" kèm lý do và rule (BR-15/BR-13) | Cùng test trên: đơn đã thu tiền thì không còn bước hủy ở mọi vai trò |
| OKA-02 số liệu riêng | Scorer thêm `oka02_top3_hit_rate`, `oka02_top3_misses`; tập `template_active` tăng từ 10 lên 20 case (OKA-099…108), có case xe chết máy trên chuyến vận tải | `test_knowledge_eval_meets_all_acceptance_criteria_and_beats_baseline`: top-3 đạt 20/20 |
| Xếp hạng biểu mẫu | Tìm biểu mẫu dùng ngưỡng riêng `TEMPLATE_MIN_SCORE = 20`, `TEMPLATE_MIN_COVERAGE = 0.10` (trước dùng chung 1,1 và 0,38 của hỏi đáp): tình huống mô tả dài vẫn tìm được đúng mẫu, câu ngoài nghiệp vụ như "mẫu đơn xin nghỉ phép" không còn ra biểu mẫu | `test_oka02_unrelated_situation_returns_no_template` |
| Kiểm thử chéo trái vai trò | `FEATURE_PROBES` trước chỉ có 5/13 tính năng, nay đủ 13; thêm test bắt buộc tính năng mới phải có probe; thêm chặn `/ai/analytics/quality` cho vai trò ngoài ADM/MGR. Không phát hiện lỗ hổng | `test_security_cross_ai.py` 14/14 |

Prompt injection: bộ test hiện có đã phủ hỏi đáp, biểu mẫu, ghi chú hồ sơ, tài liệu bị nhiễm, chứng từ và sự cố; các Agent WAA có test riêng. Không thấy thiếu.
