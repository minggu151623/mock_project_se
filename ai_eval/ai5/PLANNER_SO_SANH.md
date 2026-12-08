# WAA-01: code quyết định thứ tự bước hay để Gemini chọn

**Quyết định:** mặc định `AI_AGENT_PLANNER=CODE`, nghĩa là workflow có thứ tự cố định. Chế độ `LLM` vẫn giữ trong code và bật được bằng biến môi trường khi cần demo hoặc đo lại.

**Lý do:** ở WAA-01, Gemini chỉ được chọn thứ tự giữa ba bước không phụ thuộc nhau: kiểm trường bắt buộc, tra quy trình và soạn câu hỏi. Chạy theo thứ tự nào thì kết quả cuối cũng giống nhau. Gemini chọn đúng ở mọi chỗ có lựa chọn, nhưng không làm kết quả tốt hơn. Đổi lại, lượt chạy chậm hơn nhiều, vượt ngưỡng p95 ≤ 8 giây (AI-NFR-03), và tốn gấp 3 lượt gọi model.

Đo ngày 08/12/2026 với `gemini-3.5-flash-lite`, prompt `agent-planner-v1`. Số liệu gốc nằm ở `planner_evidence_2026-12-08.json`.

## 1. So sánh trên mỗi lượt chạy

| | Workflow (`CODE`) | Gemini chọn thứ tự (`LLM`) |
|---|---|---|
| Thời gian cả lượt, chạy thật | 2,9 giây (TRC-000016) | 18,8 giây (TRC-000014); 22,7 giây (TRC-000015) |
| Thời gian thêm cho việc chọn bước | 0 | 11,9 giây và 15,0 giây (2 lần hỏi mỗi lượt) |
| Một lần Gemini chọn bước | không có | chạy thật: 2,1–12,9 giây, trung bình 6,7 giây. Đo offline: trung vị 4,4 giây, p95 8,6 giây |
| Đạt p95 ≤ 8 giây (AI-NFR-03) | đạt | không đạt: riêng một lần chọn bước đã có p95 8,6 giây |
| Số lần gọi model mỗi lượt | 1 (trích xuất) | 3 (trích xuất + 2 lần chọn bước) |
| Số lượt chạy được mỗi ngày với giới hạn 500 lượt gọi model | khoảng 500 | khoảng 166 |
| Token thêm mỗi lượt | 0 | khoảng 2.100 token vào và 120 token ra; chi phí mỗi lượt tăng khoảng 1,6 lần |
| Chọn đúng bước | 100% (cố định) | 47/47 ở chỗ có lựa chọn |
| Khi Gemini lỗi (HTTP 503/504) | không ảnh hưởng thứ tự | chạy bước mặc định, nhưng vẫn mất thời gian chờ |
| Kết quả cuối (trường trích, câu hỏi, quy trình, bản nháp) | như nhau | như nhau |

Thời gian trích xuất của Gemini dao động từ 2,8 đến 7,6 giây giữa các lượt. Vì vậy hàng "thời gian thêm cho việc chọn bước" là phép so sánh chuẩn hơn tổng thời gian.

## 2. Đo offline: 30 trace, hỏi Gemini ở mọi bước

Lệnh: `python -m ai_eval.ai5.planner_eval --pause 4`.

Bài đo không cho Gemini biết bước nào hợp lệ, rồi chấm tool và tham số Gemini đề xuất.

| Chỉ số | Kết quả |
|---|---|
| Số lần chọn | 190; Gemini trả lời 177, lỗi 13 (11 lần HTTP 503, 2 lần HTTP 504) |
| Đúng tool và tham số | 158/177 = **89,3%**, ngưỡng SRS là 90% |
| Ở chỗ có từ 2 bước hợp lệ trở lên | **47/47 = 100%** |
| Ở bước chỉ có 1 bước hợp lệ | 111/130 = 85,4% |
| Đề xuất sai bị code chặn | 19/19; không bước sai nào được chạy |

**19 lần sai:**
- 17 lần là bước đầu của yêu cầu chưa có mã. Gemini chọn `get_request` dù `ma_yeu_cau_co_san` là null. Mô tả tool ghi "chạy đầu tiên" nên Gemini bỏ qua điều kiện "chỉ khi có mã".
- 1 lần chọn `extract_request` trước bước tìm yêu cầu trùng.
- 1 lần gọi `extract_request` mà thiếu tham số `content_ref`.

Khi chạy thật, Gemini không được hỏi ở các bước chỉ có một lựa chọn, nên những lỗi này không ảnh hưởng người dùng. Muốn qua ngưỡng 90% thì viết lại mô tả `get_request`, ví dụ "bỏ qua nếu `ma_yeu_cau_co_san` là null", rồi đo lại.

## 3. Giới hạn của bài đo

- Kết quả tool trong bài đo offline là giả lập theo nhãn của case. Bài đo chỉ chấm việc chọn bước, không chấm chất lượng trích xuất.
- Mới có 2 lượt chạy thật ở chế độ `LLM` và 1 lượt ở chế độ `CODE`. Lượt `CODE` thứ hai gặp lỗi Gemini 503 ở bước trích xuất nên không tính.
- Nhãn đúng/sai do người làm AI5 tự gắn theo luồng hợp lệ của code, chưa phải tập nghiệm thu.

## 4. Khi nào nên để model chọn bước

Model đáng dùng ở chỗ lựa chọn làm thay đổi kết quả. Ví dụ là WAA-02: khi một bước lỗi, chọn chạy lại, bỏ qua hay hỏi người dùng (`AI_AGENT_RECOVERY=LLM`, đo 18/18 đúng trên `recovery_cases.jsonl`). Ở đó model chỉ được hỏi khi có lỗi, nên không làm chậm lượt chạy bình thường.

## Chạy lại

```bash
AI_AGENT_PLANNER=LLM ...                                   # bật lại chế độ Gemini chọn bước cho dịch vụ
python -m ai_eval.ai5.planner_eval --pause 4 --out ai_eval/reports/ai5-planner/<tên>.json
```

Một lần đo tốn khoảng 190 lượt gọi model. Gói miễn phí của `gemini-3.5-flash-lite` cho 500 lượt/ngày và 15 lượt/phút.
