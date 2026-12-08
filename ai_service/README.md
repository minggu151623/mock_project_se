# Dịch vụ AI (Stage 2): phần nền tảng

Dịch vụ AI chạy riêng, cạnh phần mềm Stage 1. Nó chỉ nói chuyện với core qua HTTP API, nên `backend/`, `frontend/` và `tests/` của Stage 1 giữ nguyên. Tắt dịch vụ này đi thì phần mềm vẫn chạy bình thường.

```
Trình duyệt ── :5174 ai_web ──┬── /api ──► core (backend/, :8765)   ◄── chỉ qua API, bằng token người dùng
                              └── /ai  ──► ai_service (:8800) ──► ai_data/ai.db (DB riêng)
```

## Chạy trên máy

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements-dev.txt -r ai_service/requirements-dev.txt
.venv/bin/python -m backend.seed_be3_dev
```

Mở 3 terminal:

```bash
.venv/bin/uvicorn backend.main:create_app --factory --port 8765
```

```bash
.venv/bin/uvicorn ai_service.main:create_app --factory --port 8800
```

```bash
cd ai_web && npm install && npm run dev
```

Mở http://localhost:5174, đăng nhập bằng tài khoản của core (dữ liệu mẫu: `sal1` / `Password@123`). Vào "Tóm tắt yêu cầu (mẫu)", nhập mã một yêu cầu đang `NEW` hoặc `CLARIFYING`.

Không bật `DEV_AUTH=1` cho core khi chạy cùng dịch vụ AI. Dịch vụ AI xác thực bằng phiên thật.

Tài liệu API: http://localhost:8800/docs

## Test

```bash
.venv/bin/python -m pytest
```

```bash
.venv/bin/python -m pytest ai_service/tests ai_eval/tests
```

```bash
.venv/bin/python ai_service/scripts/check_core_untouched.py origin/main
```

- Lệnh 1 chạy toàn bộ test của core. Kết quả phải giữ nguyên như trước khi có AI.
- Lệnh 2 chạy test của AI. Các test này dựng core thật trong cùng tiến trình, không giả lập API của core.
- Lệnh 3 kiểm nhánh của bạn không đổi file nào của Stage 1. CI cũng chạy lệnh này cho mọi nhánh bắt đầu bằng `AI`.

## Biến môi trường

| Biến | Mặc định | Ý nghĩa |
|---|---|---|
| `AI_CORE_BASE_URL` | `http://127.0.0.1:8765` | Địa chỉ core |
| `AI_DB_PATH` | `ai_data/ai.db` | DB riêng của AI |
| `AI_LLM_PROVIDER` | `fake` | `fake`: chạy offline, không gửi dữ liệu ra ngoài. `gemini`: gọi Google Gemini |
| `AI_LLM_MODEL` | `gemini-3.5-flash-lite` | Model khi dùng `gemini` |
| `AI_GEMINI_API_KEY` | trống | API key của Gemini. Không đặt thì SDK đọc `GEMINI_API_KEY` hoặc `GOOGLE_API_KEY` |
| `AI_LLM_PRICE_IN_PER_MTOK`, `AI_LLM_PRICE_OUT_PER_MTOK` | `300000`, `2500000` | Giá ước tính, micro-USD trên 1 triệu token, để theo dõi chi phí. Đổi model thì đổi giá |
| `AI_LLM_TIMEOUT_S` | `8` | Timeout mỗi lần gọi model (AI-NFR-03) |
| `AI_REQUESTS_PER_MINUTE` | `20` | Giới hạn mỗi người, mỗi tính năng |
| `AI_DAILY_TOKENS_PER_USER` | `200000` | Ngân sách token mỗi người mỗi ngày (giờ Việt Nam) |
| `AI_MAX_AGENT_STEPS` | `10` | Số bước tối đa của Agent |
| `AI_AGENT_PLANNER` | `CODE` | Agent có planner (hiện WAA-01) chọn bước tiếp theo thế nào: `CODE` (thứ tự cố định) hoặc `LLM` (model đề xuất khi có hơn một bước hợp lệ, code chặn đề xuất sai). Lý do chọn `CODE` và số đo: `ai_eval/ai5/PLANNER_SO_SANH.md` |
| `AI_AGENT_RECOVERY` | `LLM` | Khi bước Agent lỗi: `LLM` (model chọn cách phục hồi trong danh sách code cho phép), `RULE` (luật cố định), `OFF` (dừng ngay như trước). Hiện áp dụng cho WAA-02 |
| `AI_PENDING_TTL_MINUTES` | `30` | Hạn xác nhận một đề xuất ghi |
| `AI_SVC_USERNAME`, `AI_SVC_PASSWORD` | trống | Tài khoản dịch vụ cho job nền |
| `AI_MAA02_RUN_AT` | `07:00` | Giờ chạy bản tin MAA-02, múi giờ Asia/Ho_Chi_Minh |

### MAA-02 — Bản tin vận hành đầu ngày

MAA-02 is deterministic and does not call an LLM. It reads the dashboard and paginated
operational lists through Core APIs using the signed-in MGR for manual generation, or
`AI_SVC_USERNAME` / `AI_SVC_PASSWORD` for the daily worker. The service account needs
DSP, FIN, and WHS roles for the role-scoped source APIs; it does not need MGR. The worker
only sends GET requests to Core. Core roles do not offer read-only variants.

- Critical: overdue transport trips and overdue vehicle rentals.
- High: confirmed orders and warehouse lots waiting for receipt.
- Counts for overdue trips, overdue rentals, and confirmed orders must match their
  corresponding dashboard metrics before a snapshot is saved. The dashboard has no
  metric for waiting-receipt lots, so that count is explicitly sourced from the lot-list API.
- Snapshots, per-manager viewed state, and local assignment state are stored only in
  the AI database. Assignments in this bulletin do not notify staff or write to Core.
- Start the AI service as usual to enable the daily worker; configure a dedicated
  service account with DSP, FIN, and WHS roles and its credentials in the process
  environment. The worker catches up once on startup if today's scheduled time has
  passed and skips dates already completed.
- MGR users can generate/update today's snapshot from the AI web page. The 10-day pilot
  baseline is `ai_eval/analytics/bulletin_cases.jsonl`; run
  `python -m ai_eval.analytics.evaluate_bulletin` to compare today's snapshot with Core
  and review 10-day critical coverage. The pilot cannot pass until ten daily snapshots exist.

Khi có API key, dùng Gemini thật theo 3 bước:

1. Cài thêm `ai_service/requirements-gemini.txt` (SDK `google-genai`).
2. Đặt `AI_LLM_PROVIDER=gemini`.
3. Đặt `AI_GEMINI_API_KEY` trong `.env` (đã nằm trong `.gitignore`) hoặc trong biến môi trường. Không commit key.

Provider này:
- yêu cầu Gemini trả JSON đúng schema;
- tắt retry của SDK, để dịch vụ AI tự quyết định retry và fallback;
- coi kết quả bị bộ lọc an toàn của Google chặn là "từ chối", rồi trả thông báo fallback.

## AI1 — Tiếp nhận và hiểu yêu cầu khách hàng

AI1 đăng ký tính năng `ai1_customer_intake` dành cho vai trò SAL, tại `POST /ai/intake/analyze`. Trang **Tiếp nhận yêu cầu khách hàng** cho phép dán nội dung website/điện thoại/email, nhập thông tin liên hệ do SAL xác nhận và tùy chọn mã hồ sơ cần làm rõ.

Luồng này bao gồm chuẩn hóa có đối chiếu đoạn gốc (SRI-01), phân loại dịch vụ/ý định (SRI-03), trích xuất field kèm nguồn và confidence (SRI-04), cùng câu hỏi và tóm tắt bàn giao (SRI-05). Các trường thiếu được tính theo schema trong code. Thông tin liên hệ không gửi tới model. Khi tạo yêu cầu mới, tất cả field bắt buộc cần confidence tối thiểu 0.90; thao tác ghi chỉ xuất hiện dưới dạng pending action để SAL xác nhận. Hồ sơ hiện hữu chỉ được ghi phần làm rõ qua endpoint PATCH trong allowlist.

Hướng dẫn và baseline ở `ai_eval/ai1/README.md`. Dữ liệu smoke trong repo không thay cho tập nghiệm thu được SAL/Process Owner duyệt.

## AI3 — Xử lý chứng từ thông minh

AI3 nhận PDF/JPG/PNG tối đa 5 MB tại `POST /ai/documents/upload`, lưu trong kho riêng của dịch vụ AI và phân tích tại `POST /ai/documents/analyze` (bắt buộc `Idempotency-Key`). Upload lặp cùng hash của cùng người dùng trả lại mã tệp cũ. Mỗi run lưu trạng thái/version; tối đa 3 lần lỗi trong cùng pipeline, đổi prompt/rule thì có thể chạy lại. Có thể đối chiếu chứng từ đã tải lên hoặc mã tệp core với một hồ sơ TRIP, RENTAL, WAREHOUSE, ORDER hoặc QUOTE. Mọi dữ liệu core chỉ đọc bằng token người dùng.

Gemini nhận ảnh/PDF qua gateway chung, kèm xác nhận người dùng rằng tệp được phép gửi ra model và đã giảm thiểu PII không cần thiết. `AI_IDP_DOCUMENT_TYPES_JSON` có thể thay danh sách nhãn; mặc định có báo giá, chấp thuận, giao nhận, kho, bàn giao xe, hóa đơn, thanh toán và sự cố. `AI_IDP_TEMPLATES_JSON` cấu hình template ACTIVE có mã, version, trạng thái, ngày hiệu lực, phạm vi vai trò, nhóm trường bắt buộc/chặn/cảnh báo/tùy chọn và dung sai. Template thiếu, hết hạn hoặc ngoài phạm vi vai trò không được dùng để kết luận hồ sơ đầy đủ. `AI_IDP_REQUIRED_FIELDS_JSON` còn được giữ để tương thích cũ nhưng chưa có provenance/version template.

Output phân biệt các trường chung và dòng hàng, giữ trang/đoạn/tọa độ nguồn, confidence và cờ chất lượng (`HANDWRITING`, `BLUR`, `LOW_RESOLUTION`, `OCCLUSION`, `POOR_LIGHTING`, `SKEW`). Sai mã/khách hàng/biển số/số lượng/tổng tiền đi qua rule code; AI không chọn tolerance hay severity. File gốc được giữ khi OCR lỗi; mỗi lượt phân tích có trạng thái, version prompt/rule và tối đa 3 lần lỗi cho mỗi pipeline. Người dùng sửa tóm tắt và lưu ghi chú review append-only ở kho AI; không ghi lên core. `ai_service.documents.processing.tom_tat_chung_tu` là tool đọc để AI5 nối vào WAA-02.

Tập và baseline smoke nằm trong `ai_eval/ai3/`; nhãn chứng từ cần được xác nhận theo PDF yêu cầu trước khi đánh giá nghiệm thu.
## Những gì nền tảng lo sẵn

| Module | Việc | Yêu cầu |
|---|---|---|
| `auth.py` | Lấy người dùng qua `GET /api/auth/me` của core. Token chỉ giữ trong bộ nhớ | AI-NFR-01, 05 |
| `core_client.py` | Gọi core: timeout, retry giới hạn cho GET, circuit breaker, danh sách ghi cho phép | AI-NFR-02 |
| `limits.py` | Kill switch, vai trò, số request/phút, ngân sách token/ngày | AI-NFR-06, 07 |
| `llm.py` | Che dữ liệu cá nhân, bọc dữ liệu chống prompt injection, output theo schema, ghi token/chi phí | AI-NFR-01, 05, 08 |
| `store.py` | Kết quả kèm phiên bản, feedback chỉ thêm, bật/tắt và rollback phiên bản, báo cáo mức dùng | AI-NFR-01, 04, 07 |
| `pending.py` | Đề xuất ghi: preview trước/sau, người xác nhận, hạn dùng, Idempotency-Key, không ghi hai lần | Hợp đồng Agent |
| `agent/runtime.py` | Runtime Agent: tool cố định, quyền, giới hạn bước, retry (chỉ lỗi tạm thời hoặc chưa rõ; lỗi dữ liệu, quyền, circuit mở thì không), timeout, trace, tiếp tục sau lỗi | WAA-01→05 |
| `jobs.py`, `batch.py` | Job nền không chạy trùng; tài khoản dịch vụ tự đăng nhập lại | AI-NFR-03 |
| `ai_eval/` | Metric (macro F1, field F1, recall@k, precision@k, confusion matrix) và runner ghi báo cáo theo phiên bản | AI-NFR-09 |
| `ai_web/src/components/` | Duyệt kết quả, so sánh trước/sau, xác nhận ghi, trích dẫn, trace, thông báo fallback | AI-NFR-02, 04 |

## Thêm một tính năng (AI2→AI5)

Làm theo tính năng mẫu `demo_request_summary` (`demo.py`, `api_demo.py`, `ai_web/src/pages/DemoSummary.jsx`).

1. **Đăng ký** trong `features.py`: tên, tiêu đề, phần sở hữu, vai trò được dùng, mức tự động hóa.
2. **Viết logic** trong module riêng, ví dụ `ai_service/intake/normalize.py`:
   - Đọc core bằng `core.get(core_path("/api/...", code), user.token)`.
   - Số tiền, tồn, lịch, trạng thái, trường còn thiếu: tính bằng code, không hỏi model.
   - Gọi model bằng `gateway.generate(...)`. Dữ liệu từ khách, tài liệu hay chứng từ đưa vào `untrusted`, không ghép thẳng vào `task`. Output là model pydantic có `extra="forbid"`.
   - Lưu bằng `store.record_result(...)`.
   - Cần ghi vào core thì gọi `pending.propose(...)`, không gọi core trực tiếp.
3. **Router** `api_<phần>.py`: gọi `limiter.guard(conn, user, FEATURE, now)` đầu tiên, rồi gọi module. Thêm `include_router` vào `main.py`.
4. **FakeProvider**: đăng ký một handler cho tính năng trong `main.py`, để dev và test chạy offline.
5. **Màn hình**: thêm trang vào `ai_web/src/pages/` và khai báo trong `PAGES` của `App.jsx`. Dùng `ReviewPanel`, `PendingActionCard`, `FallbackNotice`.
6. **Test** trong `ai_service/tests/test_<phần>.py`. Tối thiểu:
   - tắt tính năng thì trả `AI_FEATURE_DISABLED`;
   - vai trò không có quyền bị chặn;
   - output sai schema thì có fallback;
   - không đọc được dữ liệu trái quyền (core trả 403);
   - mỗi quy tắc nghiệp vụ có một test cho trường hợp sai.
7. **Eval** trong `ai_eval/<phần>/`: tập case JSONL, hàm `predict`, hàm `score`, kèm baseline không dùng ML.

### Ghi vào core

Danh sách endpoint được ghi nằm ở `WRITE_ALLOWLIST` trong `core_client.py`. Hiện chỉ có 2 endpoint:

- `POST /api/sales/requests`: tạo yêu cầu nội bộ đã được SAL xác nhận;
- `PATCH /api/sales/requests/{code}`: chỉ các trường `clarification`, `status=CLARIFYING` và `version`.

Muốn thêm endpoint thì phải hỏi cả nhóm và thêm test trong `test_guards.py`. Không được thêm các thao tác mà tài liệu cấm AI tự làm: báo giá, chấp thuận, tạo hay hủy đơn, duyệt phụ phí, thu tiền, đăng phiếu kho, đổi lịch xe.

### Agent

```python
runner = AgentRunner("waa01_intake", [tool_a, tool_b], max_steps=settings.max_agent_steps)
trace = runner.run(conn, core=core, user=user, subject_ref=request_code, policy=policy,
                   now=now, settings=settings, gateway=gateway)
```

- Tool `READ` chỉ đọc.
- Tool `PROPOSE_WRITE` chỉ được gọi `ctx.propose_write(...)`.
- Policy chọn bước tiếp theo, hai loại:
  - `ScriptedPolicy`: luồng cố định do code viết (WAA-02, 03, 04, 05).
  - `LLMPlanner` (`agent/planner.py`, WAA-01): code tính các bước hợp lệ lúc này (đủ điều kiện trước, đúng tham số) và các điểm dừng bắt buộc theo luật; khi có từ hai bước hợp lệ trở lên, model nhìn danh mục tool và dữ kiện tóm tắt rồi đề xuất bước (tool và tham số) kèm lý do. Đề xuất không khớp bước hợp lệ hoặc model lỗi thì chạy bước mặc định (`decided_by = FALLBACK`). Mỗi lần chọn nằm trong `trace["decisions"]` (`kind` = `SINGLE` / `CHOICE` / `FORCED`, `options`, `chosen`, `decided_by`, `reason`, `proposal`) và được báo qua sự kiện `decision`.
  - Đo việc chọn bước: `python -m ai_eval.ai5.planner_eval --pause 4` hỏi model ở mọi bước của 30 case WAA-01 mà không đưa danh sách bước hợp lệ, chấm tool và tham số (SRS: ≥ 90%).
  - Mặc định `AI_AGENT_PLANNER=CODE`. Ở WAA-01, các bước model được chọn thứ tự (kiểm trường, tra quy trình, soạn câu hỏi) không phụ thuộc nhau nên kết quả như nhau, còn model làm chậm khoảng 2,5 lần và tốn gấp 3 lượt gọi. Số đo ở `ai_eval/ai5/PLANNER_SO_SANH.md`.
- Phục hồi khi lỗi (`agent/recovery.py`, truyền `recovery=build_advisor(settings, gateway, FEATURE)`): khi một bước lỗi, code tính các cách được phép rồi mới cho chọn.
  - `RETRY`: chỉ tool `READ`, `retryable`, lỗi tạm thời hoặc chưa rõ, và chưa thử lại lần nào.
  - `SKIP`: chỉ tool khai báo `required=False`. Bước bị bỏ qua nằm trong `trace["skipped"]`, Agent phải báo phần thiếu cho người dùng.
  - `ASK_USER`: chỉ khi core trả 400/404/409/422 (dữ liệu nhập có thể sai). Trace dừng ở `FAILED`, `stop_reason` là câu hỏi.
  - `STOP`: luôn được phép. Lỗi quyền, tool ghi, hay đã phục hồi đủ `max_recoveries` (mặc định 2) thì chỉ còn `STOP`.
  - Còn hơn một cách thì model chọn (`LLMAdvisor`). Model chỉ nhận tên bước, mô tả tool và mã lỗi, không nhận nội dung khách. Model lỗi hoặc chọn ngoài danh sách thì dùng luật (`decided_by = FALLBACK`). Mọi lựa chọn nằm trong `trace["recoveries"]` và bảng `ai_trace_recoveries`.
- Bước nào dùng LLM: trong lúc tool chạy, runtime quan sát `LLMGateway` (`llm.observe_calls`) nên đếm được cả lời gọi gián tiếp qua tool khác. Mỗi bước có `llm = {calls, ok, failed, provider, model, reasons}`, lưu ở cột `ai_trace_steps.llm_json` và trả trong `trace.steps[].llm`. `calls = 0` nghĩa là bước chỉ chạy code/rule. Lời gọi model khi chọn cách phục hồi được báo riêng (`purpose = recovery`), còn `recovery.decided_by` cho biết ai quyết định.
- Tiến trình trực tiếp: `runner.run(..., on_event=fn)` gọi `fn` với từng sự kiện `start` (có `order_by`: `CODE` nếu thứ tự bước do code chọn), `step_start` (tool, nhãn), `llm_start`/`llm_end` (đang gọi model, kết quả lời gọi), `step_end` (kết quả, ms, số lần chạy, `llm`, lỗi nếu có), `recovery_start`, `recovery` (cách xử lý, ai chọn, lý do), `end` (trạng thái). Sự kiện không chứa đầu vào của người dùng hay chain-of-thought. `fn` lỗi thì bị bỏ qua, Agent vẫn chạy xong.
  - Mỗi Agent WAA có bản `.../stream` của endpoint chạy Agent: `POST /ai/waa/requests/complete/stream` (WAA-01), `/incidents/analyze/stream` (WAA-02), `/complaints/analyze/stream` (WAA-03), `/changes/analyze/stream` (WAA-04), `/reconcile/run/stream` (WAA-05). Bản stream trả `text/event-stream`: mỗi sự kiện là một dòng `data: {json}`, sự kiện cuối là `result` (body giống endpoint thường) hoặc `error` (`{status, error: {code, message, details}}`). Quyền, kill switch và giới hạn kiểm trước khi stream, lỗi ở bước đó vẫn trả JSON như thường. Đóng trang giữa chừng thì Agent vẫn chạy xong và lưu trace.
  - WAA-04 dùng lại kết quả cũ (cùng đầu vào, cùng phiên bản đơn) thì Agent không chạy, stream chỉ có sự kiện `result`. WAA-01 chạy tiếp từ tiến độ đã lưu thì sự kiện `start` có `steps_done` > 0.
  - Năm màn WAA dùng `stream()` trong `ai_web/src/api.js`, hook `useAgentEvents` và component `AgentProgress`.

## AI5 – Agent theo quy trình (Section 5)

Năm Agent dùng chung `agent/runtime.py` và đọc core bằng token người dùng. Mọi kết luận, số tiền, xung đột lịch do rule (code) tính; model chỉ trích dữ kiện, tóm tắt và viết nháp. Model lỗi hoặc viết sai thì dùng bản dựng bằng code.

- WAA-02, 03, 04, 05 không có tool ghi, không tạo `pending_action`.
- WAA-01 có một tool `PROPOSE_WRITE` (`save_draft`): tạo đề xuất ghi chờ SAL xác nhận, qua đúng hai API ghi của AI1 trong `WRITE_ALLOWLIST`. Agent không tự tạo yêu cầu, không báo giá, không tạo đơn.

| Tính năng | Vai trò | Endpoint | Việc |
|---|---|---|---|
| `waa05_daily_reconcile` (WAA-05) | DSP, WHS, FIN, SAL, MGR | `POST /ai/waa/reconcile/run`, `GET /ai/waa/reconcile/issues`, `POST /ai/waa/reconcile/issues/{code}/close`, `GET /ai/waa/reconcile/runs` | 20 rule đối soát; mỗi lần chạy lưu snapshot (giờ, phiên bản rule, trạng thái từng nguồn); ngoại lệ khóa theo (ngày, rule, mã hồ sơ) nên chạy lại không trùng; người phụ trách đóng từng mục |
| `waa01_request_completion` (WAA-01) | SAL | `POST /ai/waa/requests/complete` | Ghép chuỗi AI1 thành Agent: đọc yêu cầu → kiểm tra trùng (cùng số điện thoại, email, khách hàng) → chuẩn hóa, phân loại, trích xuất → kiểm trường bắt buộc → tra quy trình (tool `tra_cuu_quy_dinh` của AI2) → câu hỏi và tóm tắt → lưu bản nháp. Có yêu cầu tương tự thì dừng cho SAL xem. Gửi lại cùng nội dung thì mở lại trace cũ, không tạo bản nháp thứ hai; tool lỗi thì chạy tiếp từ bước lỗi. Trace không chứa nội dung khách và số liên hệ. Thứ tự bước mặc định do code quyết (`AI_AGENT_PLANNER=CODE`). Bật `LLM` thì `LLMPlanner` cho model chọn bước chạy trước ở giữa (kiểm trường, tra quy trình, soạn câu hỏi); kiểm tra trùng luôn trước khi phân tích, lưu nháp luôn cuối |
| `waa02_incident_assist` (WAA-02) | DSP, MGR | `POST /ai/waa/incidents/analyze` | Mức độ và người nhận việc theo rule (model chỉ được nâng mức), dữ kiện có đoạn nguồn, dữ liệu thiếu, checklist có trích dẫn, biên bản nháp theo TPL-TRN-001, thông báo nháp đã lọc cam kết. Đoạn SOP lấy qua tool `tra_cuu_quy_dinh` (AI2); chứng từ đính kèm (`attachment_code` hoặc `document_code`) tóm tắt qua `tom_tat_chung_tu` (AI3), lỗi thì ghi lý do và chạy tiếp. Bước lỗi được phục hồi theo `AI_AGENT_RECOVERY`: lịch kế tiếp của xe và tra tài liệu là bước không bắt buộc (bỏ qua thì kết quả có `skipped_steps` và `warnings`); bước đánh giá mức độ luôn bắt buộc |
| `waa03_complaint_triage` (WAA-03) | SAL, MGR | `POST /ai/waa/complaints/analyze` | Chủ đề, bộ phận, mức khẩn, cờ MGR review theo rule (model chỉ được nâng mức); bồi thường, pháp lý, dữ liệu cá nhân luôn cần MGR; cảm xúc chỉ đổi giọng phản hồi; mốc thời gian lấy từ hồ sơ; phản hồi nháp lọc cam kết và số tiền, không tự gửi |
| `waa04_change_analysis` (WAA-04) | SAL, MGR | `POST /ai/waa/changes/analyze` | Ma trận trạng thái: làm được / bị chặn / cần ngoại lệ, kèm BR áp dụng, ảnh hưởng (số liệu từ API), lựa chọn và việc cần người có quyền; cùng đầu vào và cùng phiên bản dữ liệu thì trả lại kết quả cũ |

Code ở `ai_service/waa/`. Màn hình ở `ai_web/src/pages/`: `RequestCompletion.jsx`, `DailyReconcile.jsx`, `IncidentAssist.jsx`, `ComplaintTriage.jsx`, `ChangeAnalysis.jsx`. Eval ở `ai_eval/ai5/`.

WAA-01 gọi các bước của `intake.py` (AI1) qua các hàm `load_request`, `call_model`, `validate_output`, `prepare_review`, `save_review`. `intake.analyze()` ghép đúng các hàm đó nên hành vi của AI1 không đổi. Sửa các hàm này thì chạy cả test của AI1 và WAA-01.

## Còn thiếu ở core

Xem `GAPS.md`. Gặp thiếu sót mới thì ghi vào đó, không sửa core.
