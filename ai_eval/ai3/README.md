# AI3 — Section 3: xử lý chứng từ thông minh

Phạm vi triển khai: IDP-01 phân loại/trích xuất, IDP-02 đối chiếu hồ sơ, IDP-04 tóm tắt có vùng nguồn. Tệp mới nằm trong `ai_data/files/idp/`; tệp core chỉ đọc qua API bằng token người dùng. AI3 không ghi vào core.

## An toàn dữ liệu

- Tệp lưu kèm người tải lên, SHA-256, thời gian, loại và mã tài liệu; mục đích xử lý được ghi qua feature `ai3_document_processing`. Chứng từ core chỉ được đọc bằng token của người gọi.
- Trước khi dùng Gemini, người dùng phải xác nhận mình có quyền gửi và đã che/loại dữ liệu cá nhân không cần thiết. Prompt yêu cầu bỏ qua thông tin cá nhân không liên quan. Bản hiện tại chưa tự nhận diện/che PII trên ảnh/PDF; với tài liệu chưa được giảm thiểu, không chọn xác nhận Gemini.
- File và mô tả sự cố là dữ liệu không tin cậy, không phải lệnh. Model không chọn rule; output bị ràng buộc schema, giá trị không có excerpt hoặc tọa độ nguồn bị xóa, trường bắt buộc/lệch hồ sơ được kiểm tra bằng code.
- Phân tích chỉ ghi vào kho kết quả AI và không tạo/cập nhật hồ sơ core. Mọi xác nhận chính thức và hành động nghiệp vụ còn cần người có thẩm quyền trong workflow tương ứng.
- Bộ development tách khỏi acceptance; các bản ghi tổng hợp ở corpus không chứa dữ liệu thật. Không dùng acceptance gold khi tinh chỉnh.

`AI_IDP_AMOUNT_TOLERANCE_VND` cấu hình dung sai tiền (mặc định `0`). `AI_IDP_TEMPLATES_JSON` cấu hình template ACTIVE có ID/version/status/effective date/access scope, field groups và tolerance. `AI_IDP_REQUIRED_FIELDS_JSON` chỉ còn hỗ trợ cấu hình cũ, không mang metadata template. `AI_IDP_REVIEW_CONFIDENCE` đặt ngưỡng cảnh báo duyệt thủ công (mặc định `0.80`). Rule kiểm tra chạy bằng code, không để LLM chọn ngưỡng. So sánh gồm mã, khách hàng, biển số, dòng hàng/số lượng, kilomet và số tiền khi hồ sơ core có trường tương ứng.

`AI_IDP_DOCUMENT_TYPES_JSON` thay danh sách nhãn nếu Process Owner chốt taxonomy khác. Danh sách mặc định hiện là nhãn tạm theo các loại chứng từ thường gặp trong vận tải, kho, thuê xe và tài chính.

Template versioned được cấu hình dạng JSON (giá trị không có mặt thì không có template ACTIVE):

```json
{
  "INVOICE": {
    "template_id": "INV-STD",
    "version": "3",
    "status": "ACTIVE",
    "effective_from": "2026-01-01",
    "effective_until": "2026-12-31",
    "access_scope": ["SAL", "FIN"],
    "required_fields": ["invoice_number", "amount_vnd"],
    "blocking_fields": ["invoice_number"],
    "warning_fields": ["amount_vnd", "seller_tax_code"],
    "optional_fields": ["payment_method"],
    "amount_tolerance_vnd": 1000
  }
}
```

Mẫu này chỉ là cấu trúc cấu hình, không khẳng định đây là checklist nghiệp vụ đã được duyệt.

Ví dụ cấu hình checklist sau khi đã được chốt:

```text
AI_IDP_REQUIRED_FIELDS_JSON={"INVOICE":["invoice_number","date","amount_vnd"]}
```

Khi `AI_LLM_PROVIDER=gemini`, người dùng phải xác nhận tài liệu được phép gửi tới Gemini. Ảnh/PDF đi qua `LLMGateway` để ghi nhận ngân sách và phiên bản model/prompt. `fake` không OCR tệp thật và trả `UNKNOWN` để demo luồng an toàn.

`tom_tat_chung_tu` trong `ai_service.documents.processing` là hàm đọc mà AI5 có thể gọi. Nó chỉ trả kết quả phân tích; không tạo phiếu, khoản thu, bằng chứng hay bản ghi core.

## Eval

`cases.jsonl` là smoke set văn bản tổng hợp. `visual_corpus/` có 50 tài liệu development và 150 tài liệu acceptance dạng PDF/PNG, 30 tài liệu mỗi loại trong 5 nhóm tạm; layout acceptance khác layout development. Gold acceptance không được đưa vào prompt/model input. Bộ này có case thiếu trường, sai mã/số lượng, ảnh nghiêng/mờ và 50 case tóm tắt cần Process Owner chấm. Cách tái tạo, provenance, scorer và các giới hạn nghiệm thu được ghi trong [`visual_corpus/README.md`](visual_corpus/README.md). Tập này là synthetic fixture, không chứng minh chất lượng trên scan thật hoặc chữ viết tay. Process Owner cần duyệt taxonomy/checklist và cung cấp tập đại diện được kiểm soát trước sign-off chính thức.

Chạy baseline sau khi yêu cầu eval được xác nhận:

```bash
python -m ai_eval.runner ai_eval/ai3/cases.jsonl --predict ai_eval.ai3.baseline:predict --score ai_eval.ai3.baseline:score --versions rules=idp-baseline-v1 --out ai_eval/reports
```

Scorer thị giác nhận JSONL dự đoán từ model/OCR thật; không chạy trên fake provider để tránh báo cáo số liệu giả:

```bash
python -m ai_eval.ai3.score_visual_predictions --predictions path/to/acceptance_predictions.jsonl
```
