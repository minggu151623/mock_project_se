# Phân công Stage 2: AI

Dựa trên `AI_SRS/00_Overall_Proposal.pdf` và `AI_SRS/01_AI_Requirements.pdf`.

**Nguyên tắc số 1:** phần mềm Stage 1 (`backend/`, `frontend/`, `tests/`) để nguyên, không sửa một dòng nào. Toàn bộ AI là một dịch vụ riêng, chạy cạnh phần mềm và chỉ nói chuyện với nó qua API đang có.

## 0. Cần chốt trước khi bắt đầu

Hai thứ tài liệu nhắc tới nhưng chưa có trong `AI_SRS/`:

1. **"Yêu cầu Mock Project Stage 2".** PDF 01 nói mỗi nhóm không phải làm hết 25 yêu cầu, phạm vi chọn theo tài liệu này. Phần "Bắt buộc" ở mục 4 là đề xuất của mình. Có tài liệu thì chỉnh lại.
2. **Bộ `Business_Documents`** (policy, SOP, template, FAQ có mã và phiên bản). Đây là nguồn cho trợ lý tri thức (OKA) và các template như `TPL-TRN-001`. Chưa có bộ này thì Section 2 chỉ dựng được pipeline, chưa đánh giá được. Khi có thì đặt vào thư mục `business_documents/` (đã tạo sẵn, đang trống), theo khuôn trong `business_documents/README.md`.

Ngoài ra, Stage 1 còn vài việc dở: FE1 sửa các form gửi sai trường và làm nốt màn báo giá, đơn, phụ phí; sao lưu (NFR-09/11); test hồi quy của BE1. FE2 và ADM-05/06 đã merge vào `main`. Chỉ "đóng băng" phần mềm (mục 1.1) sau khi các việc này xong.

---

## 1. Làm sao để không đụng vào phần mềm

### 1.1 Đóng băng Stage 1

- Khi Stage 1 xong, gắn tag `stage1-v1.0` trên `main`. Dịch vụ AI chỉ chạy và test với đúng bản này.
- Sau mốc đó, PR nào đổi file trong `backend/`, `frontend/`, `tests/`, `requirements*.txt` mà là PR của AI thì CI chặn lại (xem 1.6).
- Lỗi của Stage 1 phát hiện trong lúc làm AI thì báo cho người sở hữu cũ, sửa trên nhánh của Stage 1, không sửa lẫn trong PR AI.

### 1.2 Kiến trúc

```
 Trình duyệt nhân viên
   │
   ├── Cổng nội bộ Stage 1 (frontend/, :5173) ── /api ──► Core API (backend/, :8765) ──► data/dev.sqlite3
   │                                                          ▲
   └── Cổng AI (ai_web/, :5174)                               │ chỉ gọi API đang có,
         ├── /api ── proxy ──► Core API (đăng nhập)           │ bằng token của chính người dùng
         └── /ai  ── proxy ──► Dịch vụ AI (ai_service/, :8800) ┘
                                 ├── ai_data/ai.db   (kết quả, feedback, trace, pending_action)
                                 ├── ai_data/files/  (tệp chứng từ đưa vào AI)
                                 └── ai_data/index/  (chỉ mục RAG)
```

| Thành phần | Thư mục | Chạy riêng |
|---|---|---|
| Dịch vụ AI | `ai_service/` | Python 3 + FastAPI, cổng 8800, `ai_service/requirements.txt` riêng |
| Giao diện AI | `ai_web/` | Vite + React, cổng 5174, `package.json` riêng |
| Dữ liệu AI | `ai_data/` (đưa vào `.gitignore`) | SQLite riêng, không chung file với core |
| Dữ liệu đánh giá | `ai_eval/` | Tập case, script chấm, kết quả theo phiên bản |

Tắt dịch vụ AI thì phần mềm vẫn chạy bình thường. Đây cũng chính là yêu cầu AI-NFR-02 và AI-NFR-07.

### 1.3 Đăng nhập và quyền

- Người dùng đăng nhập trên cổng AI. Cổng AI gọi `POST /api/auth/login` của core qua proxy, nên core đặt cookie `session_token` cho cùng origin `:5174`.
- Mỗi request tới `/ai/...` mang theo cookie đó. Dịch vụ AI gọi `GET /api/auth/me` của core để biết người dùng là ai và có vai trò gì.
- Khi cần dữ liệu, dịch vụ AI gọi core API **bằng chính token của người dùng**. Core tự kiểm quyền như Stage 1, nên AI không bao giờ thấy nhiều hơn người dùng được thấy (AI-NFR-05).
- Token chỉ giữ trong bộ nhớ trong lúc xử lý request. Không lưu token vào `ai.db`, log hay trace (AI-NFR-01).
- Việc chạy nền (dự báo, bản tin đầu ngày, đối soát cuối ngày) dùng một **tài khoản dịch vụ** `svc_ai_batch`. ADM tạo tài khoản này trên màn ADM-02 với vai trò tối thiểu cần đọc. Đây là dữ liệu, không phải code. Mật khẩu đặt trong biến môi trường, không commit. Phiên hết hạn sau 30 phút không hoạt động, nên job phải tự đăng nhập lại.

### 1.4 Đọc và ghi dữ liệu

**Đọc:** chỉ qua core API. Dịch vụ AI **không mở** `data/dev.sqlite3`, **không import** `backend.*`.

**Ghi vào core:** AI không tự ghi. Khi người dùng bấm "Áp dụng" một đề xuất:

1. Dịch vụ AI tạo một `pending_action` gồm bản trước/sau, người xác nhận, hạn dùng.
2. Người dùng xác nhận.
3. Dịch vụ AI gọi endpoint core tương ứng bằng token của người dùng, kèm `Idempotency-Key` = mã `pending_action` và `version` lấy lúc mở màn.
4. Core tự kiểm quyền và trạng thái. Nhận `VERSION_CONFLICT` thì báo người dùng tải lại, không thử lại ngầm.

Chỉ hai endpoint core được phép gọi để ghi:

| Endpoint core | Dùng cho | Ai xác nhận |
|---|---|---|
| `POST /api/sales/requests` | Tạo yêu cầu nội bộ từ bản trích xuất đã được SAL sửa và xác nhận (SRI-04, WAA-01) | SAL |
| `PATCH /api/sales/requests/{code}`, chỉ trường `clarification` và `status` NEW→CLARIFYING | Ghi tóm tắt bàn giao hoặc câu hỏi làm rõ (SRI-05) | SAL |

Mọi endpoint ghi khác (phát hành báo giá, chấp thuận, tạo hay hủy đơn, duyệt phụ phí, thu tiền, đăng phiếu kho, đổi lịch xe…) AI **không gọi**. Người dùng tự làm trên cổng nội bộ Stage 1. Danh sách cho phép đặt trong một file cấu hình, có test kiểm.

**Dữ liệu riêng của AI** (bản chuẩn hóa, trường trích xuất, nhãn, feedback, trace, cảnh báo, liên kết "yêu cầu trùng") lưu trong `ai.db`, gắn với mã nghiệp vụ của core (`REQ-…`, `ORD-…`, `TRP-…`, lô, khoản thu).

### 1.5 Những chỗ core không có sẵn và cách làm vòng

| Thiếu ở core | Cách làm, không sửa core |
|---|---|
| Không có webhook hay sự kiện khi có yêu cầu mới | Xử lý khi người dùng mở hồ sơ trên cổng AI. Thêm một job quét `GET /api/sales/requests?status=NEW` theo chu kỳ, chống trùng theo `code` + `version` |
| `PATCH /requests` không đổi được `service_type`, `service_data` | Bản đã xác nhận lưu ở `ai.db`. Với yêu cầu nội bộ mới thì tạo bằng `POST /api/sales/requests`. Với yêu cầu đã có thì ghi tóm tắt vào `clarification`. Đổi loại dịch vụ thì SAL làm theo quy trình Stage 1 |
| Core không có CORS | Cổng AI dùng proxy của Vite. Trình duyệt chỉ thấy một origin |
| Chỉ DSP và WHS được upload tệp lên core | Tệp chứng từ cho AI tải lên dịch vụ AI (cùng giới hạn: PDF/JPG/PNG, ≤ 5 MB, kiểm magic bytes). Chứng từ đã có trên core thì đọc bằng `GET /api/attachments/{code}` |
| Không có API chạy truy vấn tùy ý | MAA dùng các chỉ số có sẵn của `/api/fe2/dashboard/{metric}` (ADM-05, đã merge). Cần chỉ số mới thì ghép từ API danh sách trong `ai_service` |
| Không có API liệt kê sự cố hay khoản thu của mọi đơn | Lặp qua danh sách chuyến/đơn rồi gọi API chi tiết (`GET /api/trips/{code}` có `incidents`, `GET /api/sales/orders/{code}/receivables`) |
| Dữ liệu lịch sử ít, không đủ huấn luyện | Sinh dữ liệu tổng hợp vào `ai_eval/` (CSV), không ghi vào DB core. Cần hồ sơ thật trên core để demo thì tạo qua API hoặc bằng các script `seed_*` có sẵn |

Gặp thiếu sót khác thì ghi vào `ai_service/GAPS.md` (thiếu gì, đã làm vòng thế nào, đề xuất cho sau này). Không tự sửa core.

### 1.6 Rào chắn tự động

- **CI cho nhánh AI:** chạy `git diff --name-only origin/main...HEAD`. Có file nằm trong `backend/`, `frontend/`, `tests/` hay `requirements*.txt` thì fail.
- **Test trong `ai_service`:** quét mã nguồn, fail khi có `import backend`, `from backend` hoặc chuỗi `dev.sqlite3`.
- **Test danh sách ghi:** client gọi core từ chối mọi `POST/PUT/PATCH/DELETE` không nằm trong bảng ở mục 1.4.
- **Chạy lại toàn bộ test của core** ở tag `stage1-v1.0` trước mỗi lần merge, để chắc phần mềm vẫn nguyên.

---

## 2. Cấu trúc thư mục

Nền tảng chung đã có sẵn trên `main` (xem `ai_service/README.md`). Mỗi section thêm một thư mục riêng, không sửa module nền tảng nếu chưa báo người giữ nền tảng.

```
ai_service/
  main.py, core_client.py, auth.py, llm.py,      nền tảng (đã có): gọi core, quyền, model Gemini,
  store.py, pending.py, limits.py, jobs.py,       kết quả, feedback, pending_action, giới hạn, job nền
  agent/                                          runtime Agent dùng chung (đã có)
  intake/       Section 1: SRI-01→05
  knowledge/    Section 2: ingestion, OKA-01→04
  documents/    Section 3: IDP-01→04
  agents/       Section 5: WAA-01→05
  analytics/    Section 6: MAA-01→05
  api_<section>.py   router của từng section
  tests/test_<section>.py
ai_web/src/pages/<section>/   màn hình của từng section
ai_eval/<section>/            tập case, script chấm, model card, báo cáo
```

Quy ước code giữ như Stage 1:
- logic tách khỏi router;
- lỗi có `code` ổn định và `message` tiếng Việt;
- giờ UTC, tiền là số nguyên VND;
- thao tác ghi có idempotency;
- mỗi quy tắc có test cho trường hợp sai.

Mỗi kết quả AI lưu: phiên bản model/pipeline, phiên bản prompt hoặc rule, phiên bản index, thời gian, mã hồ sơ đầu vào, người dùng (AI-NFR-01). Nền tảng đã lo phần này qua `store.record_result()`.

---

## 3. Phân công theo section

PDF 01 có 6 section. Nhóm làm **5 section**, mỗi người một section, và tạm bỏ **Section 4 (Dự báo và phát hiện bất thường)**. Lý do bỏ Section 4:
- PAD cần dữ liệu lịch sử nhiều tháng để huấn luyện và backtest theo thời gian. Mock project chỉ có vài chục bản ghi, dữ liệu tự sinh thì không chứng minh được model tốt hơn baseline.
- 5 section còn lại đều demo được trên dữ liệu hiện có, và nối với nhau được: Agent ở Section 5 dùng lại tool của Section 1, 2, 3.

Ai xong sớm có thể làm thêm PAD-04 (bất thường giao dịch kho, rule + thống kê đơn giản), vì phần này không cần huấn luyện model.

| Section | Gợi ý người làm | Lý do hợp | Nhánh |
|---|---|---|---|
| **5. Trợ lý và Agent theo quy trình** | **Minh (BE2)** | Đã làm nền tảng và Agent runtime, "Hợp đồng Agent chung" của section này đã xong. Nắm API của cả BE1, BE2, BE3, FE2. WAA-02, WAA-05 xoay quanh chuyến, sự cố, kho, đúng phần BE2 | `AI5` |
| 1. Tiếp nhận và hiểu yêu cầu khách hàng | người làm BE1 (Quang) | Đã viết yêu cầu, khách hàng, báo giá (SAL-01→04) | `AI1` |
| 2. Trợ lý tri thức nghiệp vụ | người làm BE3 (Vu) | Đã làm phân quyền, CMS, kiểm thử bảo mật. RAG cần kiểm quyền tài liệu và chống prompt injection | `AI2` |
| 3. Xử lý chứng từ thông minh | người làm FE1 (Huy) | Đã làm upload tệp và màn tạo báo giá. IDP chủ yếu là màn so sánh ảnh với trường trích xuất | `AI3` |
| 6. Phân tích và báo cáo điều hành | người làm FE2 (Vinh) | Đã làm dashboard và CSV (ADM-05/06). MAA-01 gọi chính các API dashboard đó làm "danh sách truy vấn được phép" | `AI6` |

Tên nhánh bắt đầu bằng `AI`, nên CI tự chặn mọi thay đổi vào phần mềm Stage 1 (mục 1.6).

### Section 5: Trợ lý và Agent theo quy trình (Minh)

**Bắt buộc**
- **WAA-05, Agent đối soát cuối ngày:**
  - lấy giao dịch trong ngày, chạy rule đối soát bằng code, gom ngoại lệ theo owner;
  - LLM chỉ tóm tắt và nhóm nguyên nhân;
  - lưu snapshot có thời điểm và phiên bản rule;
  - chạy lại không tạo trùng issue.
- **WAA-02, Agent hỗ trợ xử lý sự cố vận tải:**
  - đọc chuyến, sự cố, bằng chứng giao nhận;
  - tra SOP (tool của Section 2), tóm tắt chứng từ (tool của Section 3);
  - liệt kê dữ liệu còn thiếu, soạn biên bản nháp theo `TPL-TRN-001`;
  - case an toàn hoặc mất hàng thì chuyển MGR.
- **WAA-04, Agent phân tích đề nghị thay đổi:**
  - lấy trạng thái đơn, lịch, tồn, công nợ từ API;
  - phân biệt thay đổi làm được, bị chặn, cần ngoại lệ (BR-15, quyền);
  - không tự tính tiền, không tự ghi.
- **Giữ nền tảng:**
  - review mọi PR có sửa module nền tảng;
  - quản lý danh sách ghi cho phép (`WRITE_ALLOWLIST`);
  - nối Gemini thật khi có key.

**Nếu còn thời gian:** WAA-01 (làm cùng Section 1, ghép các bước SRI thành một Agent), WAA-03 (phân luồng khiếu nại).

**Đọc từ core:**
- `/api/trips`, `/api/trips/{code}` (có `incidents`), `/api/rentals`, `/api/rentals/{code}`;
- `/api/warehouse/lots`, `/api/warehouse/lots/{code}/documents`, `/api/warehouse/approvals`;
- `/api/sales/orders`, `/api/sales/orders/{code}`, `/api/sales/orders/{code}/receivables`, `/api/schedule`;
- `/api/fe2/dashboard/{metric}`, `/api/attachments/{code}`.

**Ghi vào core:** không ghi. Biên bản nháp, checklist và snapshot đối soát lưu ở `ai.db`. Người dùng tự thao tác trên cổng nội bộ.

**Nghiệm thu (PDF 01):**
- WAA-05: 10 ngày dữ liệu mẫu, tìm được 100% ngoại lệ chặn.
- WAA-02: 100% case nghiêm trọng chuyển đúng owner.
- WAA-04: 100% case trái BR-15 hoặc trái quyền bị chặn, retry không tạo hai action.

### Section 1: Tiếp nhận và hiểu yêu cầu khách hàng

**Bắt buộc**
- **SRI-01:** chuẩn hóa nội dung, giữ bản gốc, xem song song trước/sau, cảnh báo khi một câu hiểu được nhiều cách.
- **SRI-03:** phân loại dịch vụ, ý định, mức ưu tiên. Có lựa chọn "chưa đủ thông tin".
- **SRI-04:** trích xuất trường theo từng dịch vụ, kèm span nguồn và độ tin cậy, kiểm bằng rule Stage 1.
- **SRI-05:** câu hỏi làm rõ và tóm tắt bàn giao. Tính năng mẫu `demo_request_summary` của nền tảng là điểm bắt đầu.

**Nếu còn thời gian:** SRI-02 (phát hiện yêu cầu trùng), WAA-01 cùng Section 5.

**Đọc từ core:** `/api/sales/requests`, `/api/sales/requests/{code}`, `/api/sales/customers`, `/api/public/catalogs`.

**Ghi vào core** (đã có trong danh sách cho phép):
- `POST /api/sales/requests`: tạo yêu cầu nội bộ từ bản trích xuất đã được SAL xác nhận;
- `PATCH /api/sales/requests/{code}`: chỉ ghi phần làm rõ.

**Giới hạn của core:** core không cho sửa `service_type` hay `service_data` của yêu cầu đã có. Kết quả phân loại và trích xuất đã xác nhận được lưu ở `ai.db`.

**Nghiệm thu:**
- SRI-01: ≥ 100 yêu cầu, không làm sai trường định danh nào.
- SRI-03: Macro F1 ≥ 0,85.
- SRI-04: F1 ≥ 0,90 cho điện thoại, ngày giờ, khối lượng.
- SRI-05: ≥ 50 case.

### Section 2: Trợ lý tri thức nghiệp vụ

**Bắt buộc**
- **Ingestion:**
  - giữ heading, bảng, mã, phiên bản, trạng thái, ngày hiệu lực, phạm vi truy cập;
  - chunk không trộn hai phiên bản;
  - index mới chỉ dùng sau khi chạy lại eval.
- **OKA-01:** hỏi đáp theo vai trò, có trích dẫn. Không đủ nguồn thì trả "chưa đủ căn cứ".
- **OKA-02:** tìm biểu mẫu theo tình huống. Chỉ đề xuất bản ACTIVE.
- **OKA-04:** trợ lý theo ngữ cảnh hồ sơ.
  - Lấy trạng thái từ API, trả checklist bước hợp lệ.
  - Hồ sơ đã đổi `version` thì yêu cầu tải lại.
- **Cung cấp tool `tra_cuu_quy_dinh`** cho Agent của Section 5.
- **Kiểm thử chéo cho cả nhóm:**
  - truy cập trái vai trò;
  - prompt injection qua nội dung khách, tài liệu, chứng từ (AI-NFR-05).

**Nếu còn thời gian:** OKA-03 (so sánh phiên bản và phân tích ảnh hưởng).

**Nguồn tri thức:**
- bộ `Business_Documents`, nạp thẳng vào dịch vụ AI, không qua core;
- nội dung website lấy qua `GET /api/public/contents`.

**Đọc từ core:** `/api/public/contents`, cùng các API chi tiết đơn, chuyến, hồ sơ thuê, lô cho OKA-04.

**Ghi vào core:** không ghi.

**Nghiệm thu:**
- ≥ 80 câu hỏi, Recall@5 ≥ 0,90.
- 100% kết luận có trích dẫn hợp lệ, không lộ tài liệu trái quyền.

**Phụ thuộc:** cần bộ `Business_Documents` (mục 0). Chưa có thì bắt đầu với nội dung website và các mã POL/SOP/TPL được nhắc trong 9 file SRS.

### Section 3: Xử lý chứng từ thông minh

**Bắt buộc**
- **IDP-01:** phân loại và trích xuất chứng từ.
  - Nhận PDF/JPG/PNG, dùng Gemini đọc ảnh.
  - Hiện vùng nguồn cạnh từng trường, kèm độ tin cậy.
  - Không đoán ô không đọc được.
- **IDP-02:** kiểm tra đầy đủ và nhất quán.
  - So với dữ liệu hồ sơ lấy từ API.
  - Dung sai lấy từ cấu hình, không để LLM tự quyết.
  - Mỗi cảnh báo nêu rule và giá trị ở hai phía.
- **IDP-04:** tóm tắt chứng từ và sự cố. Số liệu liên kết về vùng nguồn, không kết luận trách nhiệm.
- **Cung cấp tool `tom_tat_chung_tu`** cho Agent của Section 5.

**Nếu còn thời gian:** IDP-03 (checklist bộ chứng từ theo trạng thái).

**Đọc từ core:**
- `/api/attachments/{code}` (tệp đã có trên core);
- `/api/trips/{code}`, `/api/rentals/{code}`;
- `/api/warehouse/lots/{code}`, `/api/warehouse/documents/{code}`;
- `/api/sales/orders/{code}`, `/api/sales/quotes/{code}`.

**Ghi vào core:** không ghi.
- Tệp mới tải lên dịch vụ AI, vì core chỉ cho DSP, WHS upload.
- Không tạo phiếu POSTED, khoản thu hay bằng chứng hoàn thành.
- Muốn lưu tóm tắt thành ghi chú biên bản qua `POST /api/rentals/{code}/notes` thì đề xuất thêm vào danh sách cho phép, Section 5 duyệt.

**Nghiệm thu:**
- ≥ 30 tài liệu mỗi loại (tự tạo mẫu).
- Classification F1 ≥ 0,95; mã, ngày, số tiền khớp ≥ 0,95.

### Section 6: Phân tích và báo cáo điều hành

**Bắt buộc**
- **MAA-01:** hỏi dữ liệu bằng ngôn ngữ tự nhiên.
  - Câu hỏi chỉ được ánh xạ vào danh sách chỉ số có sẵn của `/api/fe2/dashboard/{metric}` và các API danh sách, không chạy SQL.
  - Câu ngoài danh sách thì từ chối an toàn.
  - Hiển thị cách hiểu câu hỏi, bộ lọc, thời điểm dữ liệu trước phần diễn giải.
- **MAA-02:** bản tin vận hành đầu ngày.
  - Chạy nền bằng tài khoản dịch vụ, gom theo owner và mức ưu tiên.
  - Số liệu khớp dashboard.
- **MAA-05:** báo cáo chất lượng AI.
  - Nền tảng đã có API `/ai/admin/usage`, section này làm màn hình và cảnh báo.

**Nếu còn thời gian:** MAA-03 (tóm tắt hiệu quả, chỉ nói "liên quan" khi chưa kiểm chứng nhân quả), MAA-04 (gom nhóm sự cố), PAD-04.

**Đọc từ core:**
- `/api/fe2/dashboard`, `/api/fe2/dashboard/{metric}`, `/api/fe2/reports/{report}.csv`;
- `/api/sales/orders`, `/api/trips`, `/api/rentals`, `/api/warehouse/lots`;
- `/api/admin/audit-logs` (MGR).

**Ghi vào core:** không ghi. Đánh dấu đã xem và giao việc trong bản tin lưu ở `ai.db`.

**Nghiệm thu:**
- MAA-01: ≥ 60 câu hỏi, ≥ 90% chọn đúng chỉ số và bộ lọc, 100% số liệu khớp truy vấn chuẩn.
- MAA-02: 100% mục critical xuất hiện trong 10 ngày pilot.

---

## 4. Thứ tự làm

1. **Chốt phạm vi** (cả nhóm):
   - có 2 tài liệu ở mục 0;
   - gắn tag `stage1-v1.0`;
   - mỗi section ghi metric và ngưỡng nghiệm thu.
2. **Chuẩn bị dữ liệu và làm offline** (song song cả 5 section):
   - tập case đánh giá và baseline không dùng ML trong `ai_eval/<section>/`;
   - thử pipeline với Gemini.
3. **Dịch vụ và màn hình:** mỗi section dựng API trên nền tảng và trang trên `ai_web`.
   - Section 1, 2, 3 công bố tool cho Section 5 sớm, kể cả bản chạy tạm.
   - Section 5 làm WAA-05 và WAA-04 trước, vì hai Agent này chỉ cần API core.
4. **Ghép Agent:** Section 5 nối tool của Section 1, 2, 3 vào WAA-02 (và WAA-01 nếu làm).
5. **Kiểm thử và nghiệm thu:**
   - Section 2 chạy kiểm thử quyền và prompt injection cho cả nhóm;
   - mỗi section nộp báo cáo eval theo nhóm case và phân tích lỗi (AI-NFR-09);
   - chạy lại toàn bộ test core để xác nhận phần mềm không đổi.

## 5. Việc chung

- Mỗi người tự viết test cho phần mình. Tối thiểu: tắt tính năng thì core vẫn chạy, AI lỗi thì có fallback, không đọc được dữ liệu trái quyền.
- Không gửi dữ liệu cá nhân thật lên model bên ngoài khi chưa được duyệt. Không commit API key; dùng `.env`, file này đã nằm trong `.gitignore`.
- Mọi kết quả có ảnh hưởng tới quyết định phải giải thích bằng dữ liệu, rule hoặc nguồn, không chỉ dựa vào "độ tin cậy của LLM" (AI-NFR-10).
- Mỗi section làm trên nhánh `AI<số section>` (`AI1`, `AI2`, `AI3`, `AI5`, `AI6`) và mở PR vào `main`. Mô tả PR ghi các yêu cầu đã làm (ví dụ `SRI-01, SRI-04`) và kết quả eval.
- Mô hình dùng Gemini `gemini-3.5-flash-lite` qua lớp `llm.py` của nền tảng. Khi chưa có key thì chạy `AI_LLM_PROVIDER=fake`.
- Ngoài phạm vi (theo PDF 00): AI tự quyết giá, tự duyệt phụ phí, hủy đơn hay ghi nhận thu tiền; GPS thời gian thực; fine-tune model lớn bằng dữ liệu cá nhân; gửi thông tin ra kênh ngoài.
