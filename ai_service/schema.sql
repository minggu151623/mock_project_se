-- Dữ liệu riêng của dịch vụ AI. Không dùng chung file với DB của core.
-- Mọi bản ghi gắn với hồ sơ core bằng mã nghiệp vụ (REQ-…, ORD-…, TRP-…), không bằng khóa ngoại.

CREATE TABLE IF NOT EXISTS ai_codes (
    prefix TEXT PRIMARY KEY,
    last_value INTEGER NOT NULL
);

-- Bật/tắt từng tính năng (kill switch, AI-NFR-07). Dòng không có thì dùng mặc định trong config.
CREATE TABLE IF NOT EXISTS feature_flags (
    feature TEXT PRIMARY KEY,
    enabled INTEGER NOT NULL CHECK (enabled IN (0, 1)),
    reason TEXT NOT NULL,
    updated_by TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

-- Phiên bản prompt/model/index/rule theo tính năng. Mỗi (feature, kind) có tối đa một bản ACTIVE.
-- Rollback = kích hoạt lại bản cũ, không sửa release ứng dụng (AI-NFR-07).
CREATE TABLE IF NOT EXISTS component_versions (
    id INTEGER PRIMARY KEY,
    feature TEXT NOT NULL,
    kind TEXT NOT NULL CHECK (kind IN ('PROMPT', 'MODEL', 'INDEX', 'RULE', 'PIPELINE')),
    version TEXT NOT NULL,
    payload_json TEXT NOT NULL DEFAULT '{}',
    eval_report TEXT,
    active INTEGER NOT NULL DEFAULT 0 CHECK (active IN (0, 1)),
    created_by TEXT NOT NULL,
    created_at TEXT NOT NULL,
    UNIQUE (feature, kind, version)
);
CREATE UNIQUE INDEX IF NOT EXISTS ux_component_active
    ON component_versions(feature, kind) WHERE active = 1;

-- Kết quả AI (AI-NFR-01): lưu phiên bản, thời gian, tham chiếu đầu vào, người dùng.
-- Không lưu token, secret hay toàn bộ dữ liệu nhạy cảm.
CREATE TABLE IF NOT EXISTS ai_results (
    id INTEGER PRIMARY KEY,
    code TEXT NOT NULL UNIQUE,
    feature TEXT NOT NULL,
    subject_ref TEXT NOT NULL,
    subject_version INTEGER,
    username TEXT NOT NULL,
    versions_json TEXT NOT NULL,
    input_ref_json TEXT NOT NULL,
    output_json TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'PROPOSED'
        CHECK (status IN ('PROPOSED', 'ACCEPTED', 'EDITED', 'REJECTED')),
    result_version INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_ai_results_subject ON ai_results(feature, subject_ref);

-- Feedback gắn với phiên bản kết quả (AI-NFR-04). Chỉ thêm, không sửa, không xóa.
CREATE TABLE IF NOT EXISTS ai_feedback (
    id INTEGER PRIMARY KEY,
    result_code TEXT NOT NULL REFERENCES ai_results(code),
    result_version INTEGER NOT NULL,
    decision TEXT NOT NULL CHECK (decision IN ('ACCEPT', 'EDIT', 'REJECT')),
    corrected_json TEXT,
    comment TEXT,
    username TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TRIGGER IF NOT EXISTS trg_ai_feedback_no_update BEFORE UPDATE ON ai_feedback
BEGIN SELECT RAISE(ABORT, 'ai_feedback là bản ghi chỉ thêm'); END;
CREATE TRIGGER IF NOT EXISTS trg_ai_feedback_no_delete BEFORE DELETE ON ai_feedback
BEGIN SELECT RAISE(ABORT, 'ai_feedback là bản ghi chỉ thêm'); END;

-- Trace của Agent/pipeline: đủ để audit, không lưu chain-of-thought.
CREATE TABLE IF NOT EXISTS ai_traces (
    id INTEGER PRIMARY KEY,
    code TEXT NOT NULL UNIQUE,
    feature TEXT NOT NULL,
    subject_ref TEXT NOT NULL,
    username TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('RUNNING', 'DONE', 'NEED_USER', 'LIMIT_REACHED',
                                            'FAILED', 'DISABLED')),
    stop_reason TEXT,
    state_json TEXT NOT NULL DEFAULT '{}',
    steps_used INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_ai_traces_subject ON ai_traces(feature, subject_ref, username);

CREATE TABLE IF NOT EXISTS ai_trace_steps (
    id INTEGER PRIMARY KEY,
    trace_code TEXT NOT NULL REFERENCES ai_traces(code),
    seq INTEGER NOT NULL,
    tool TEXT NOT NULL,
    args_json TEXT NOT NULL,
    outcome TEXT NOT NULL CHECK (outcome IN ('OK', 'ERROR', 'TIMEOUT', 'DENIED', 'INVALID')),
    result_summary TEXT,
    sources_json TEXT NOT NULL DEFAULT '[]',
    attempt INTEGER NOT NULL DEFAULT 1,
    duration_ms INTEGER NOT NULL,
    created_at TEXT NOT NULL,
    -- Lời gọi model trong bước: {provider, model, calls, ok, failed, reasons}. calls = 0: bước chỉ chạy code/rule.
    llm_json TEXT,
    UNIQUE (trace_code, seq)
);

-- Lựa chọn phục hồi khi một bước lỗi: cách nào được phép (do code tính), cách được chọn, ai chọn.
CREATE TABLE IF NOT EXISTS ai_trace_recoveries (
    id INTEGER PRIMARY KEY,
    trace_code TEXT NOT NULL REFERENCES ai_traces(code),
    seq INTEGER NOT NULL,
    tool TEXT NOT NULL,
    outcome TEXT NOT NULL,
    error_code TEXT,
    allowed_json TEXT NOT NULL,
    action TEXT NOT NULL CHECK (action IN ('RETRY', 'SKIP', 'ASK_USER', 'STOP')),
    decided_by TEXT NOT NULL CHECK (decided_by IN ('RULE', 'LLM', 'FALLBACK')),
    reason TEXT NOT NULL,
    question TEXT,
    prompt_version TEXT,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_ai_trace_recoveries_trace ON ai_trace_recoveries(trace_code);

-- Hành động ghi vào core luôn qua đây: preview trước/sau, người xác nhận, hạn dùng.
-- Mã hành động là Idempotency-Key gửi sang core.
CREATE TABLE IF NOT EXISTS pending_actions (
    id INTEGER PRIMARY KEY,
    code TEXT NOT NULL UNIQUE,
    feature TEXT NOT NULL,
    subject_ref TEXT NOT NULL,
    method TEXT NOT NULL,
    path TEXT NOT NULL,
    body_json TEXT NOT NULL,
    before_json TEXT NOT NULL,
    after_json TEXT NOT NULL,
    summary TEXT NOT NULL,
    approver TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'PENDING'
        CHECK (status IN ('PENDING', 'EXECUTING', 'EXECUTED', 'FAILED', 'OUTCOME_UNKNOWN',
                          'REJECTED', 'EXPIRED')),
    result_json TEXT,
    error_json TEXT,
    created_by TEXT NOT NULL,
    created_at TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    decided_at TEXT
);
CREATE INDEX IF NOT EXISTS ix_pending_actions_approver ON pending_actions(approver, status);

-- Job nền: cùng job_key chỉ có một job đang chạy hoặc chờ (AI-NFR-03).
CREATE TABLE IF NOT EXISTS ai_jobs (
    id INTEGER PRIMARY KEY,
    code TEXT NOT NULL UNIQUE,
    kind TEXT NOT NULL,
    job_key TEXT NOT NULL,
    payload_json TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('QUEUED', 'RUNNING', 'DONE', 'FAILED')),
    attempts INTEGER NOT NULL DEFAULT 0,
    max_attempts INTEGER NOT NULL DEFAULT 3,
    result_json TEXT,
    error TEXT,
    created_by TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE UNIQUE INDEX IF NOT EXISTS ux_ai_jobs_active
    ON ai_jobs(kind, job_key) WHERE status IN ('QUEUED', 'RUNNING');

-- MAA-02 morning bulletin snapshots and AI-only review/assignment state.
CREATE TABLE IF NOT EXISTS ai_morning_bulletins (
    bulletin_date TEXT PRIMARY KEY,
    generated_at TEXT NOT NULL,
    data_as_of TEXT NOT NULL,
    dashboard_counts_json TEXT NOT NULL,
    source_counts_json TEXT NOT NULL,
    quality_json TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS ai_morning_bulletin_items (
    bulletin_date TEXT NOT NULL REFERENCES ai_morning_bulletins(bulletin_date) ON DELETE CASCADE,
    item_code TEXT NOT NULL,
    source_type TEXT NOT NULL CHECK (source_type IN ('TRIP', 'RENTAL', 'ORDER', 'WAREHOUSE')),
    priority TEXT NOT NULL CHECK (priority IN ('CRITICAL', 'HIGH')),
    owner_key TEXT NOT NULL,
    owner_label TEXT NOT NULL,
    title TEXT NOT NULL,
    status TEXT NOT NULL,
    summary TEXT NOT NULL,
    due_at TEXT,
    details_json TEXT NOT NULL DEFAULT '{}',
    PRIMARY KEY (bulletin_date, item_code)
);
CREATE INDEX IF NOT EXISTS ix_ai_morning_bulletin_priority
    ON ai_morning_bulletin_items(bulletin_date, priority, owner_key);
CREATE TABLE IF NOT EXISTS ai_morning_bulletin_assignments (
    bulletin_date TEXT NOT NULL,
    item_code TEXT NOT NULL,
    assigned_to TEXT NOT NULL,
    assigned_by TEXT NOT NULL,
    assigned_at TEXT NOT NULL,
    PRIMARY KEY (bulletin_date, item_code),
    FOREIGN KEY (bulletin_date, item_code)
        REFERENCES ai_morning_bulletin_items(bulletin_date, item_code) ON DELETE CASCADE
);
CREATE TABLE IF NOT EXISTS ai_morning_bulletin_views (
    bulletin_date TEXT NOT NULL,
    item_code TEXT NOT NULL,
    username TEXT NOT NULL,
    viewed_at TEXT NOT NULL,
    PRIMARY KEY (bulletin_date, item_code, username),
    FOREIGN KEY (bulletin_date, item_code)
        REFERENCES ai_morning_bulletin_items(bulletin_date, item_code) ON DELETE CASCADE
);

-- Mức dùng model cho giới hạn ngân sách (AI-NFR-06) và báo cáo chất lượng (MAA-05).
CREATE TABLE IF NOT EXISTS llm_usage (
    id INTEGER PRIMARY KEY,
    feature TEXT NOT NULL,
    username TEXT NOT NULL,
    provider TEXT NOT NULL,
    model TEXT NOT NULL,
    prompt_version TEXT,
    input_tokens INTEGER NOT NULL CHECK (input_tokens >= 0),
    output_tokens INTEGER NOT NULL CHECK (output_tokens >= 0),
    cost_micro_usd INTEGER NOT NULL CHECK (cost_micro_usd >= 0),
    latency_ms INTEGER NOT NULL,
    outcome TEXT NOT NULL CHECK (outcome IN ('OK', 'INVALID_OUTPUT', 'REFUSED', 'ERROR', 'TIMEOUT')),
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_llm_usage_user_day ON llm_usage(username, created_at);

-- Nhật ký thay đổi cấu hình AI (bật/tắt, đổi phiên bản). Chỉ thêm.
CREATE TABLE IF NOT EXISTS ai_audit (
    id INTEGER PRIMARY KEY,
    actor TEXT NOT NULL,
    action TEXT NOT NULL,
    target TEXT NOT NULL,
    before_json TEXT,
    after_json TEXT,
    reason TEXT,
    created_at TEXT NOT NULL
);
CREATE TRIGGER IF NOT EXISTS trg_ai_audit_no_update BEFORE UPDATE ON ai_audit
BEGIN SELECT RAISE(ABORT, 'ai_audit là bản ghi chỉ thêm'); END;
CREATE TRIGGER IF NOT EXISTS trg_ai_audit_no_delete BEFORE DELETE ON ai_audit
BEGIN SELECT RAISE(ABORT, 'ai_audit là bản ghi chỉ thêm'); END;

-- ===================== AI3: IDP hồ sơ chứng từ =====================
-- Metadata/tệp do AI3 tải lên; không tạo hay cập nhật dữ liệu nghiệp vụ trên core.
CREATE TABLE IF NOT EXISTS idp_documents (
    id INTEGER PRIMARY KEY,
    code TEXT NOT NULL UNIQUE,
    uploaded_by TEXT NOT NULL,
    original_name TEXT NOT NULL,
    stored_name TEXT NOT NULL UNIQUE,
    content_type TEXT NOT NULL CHECK (content_type IN ('application/pdf', 'image/jpeg', 'image/png')),
    size_bytes INTEGER NOT NULL CHECK (size_bytes BETWEEN 1 AND 5242880),
    sha256 TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_idp_documents_owner ON idp_documents(uploaded_by, created_at);
CREATE TRIGGER IF NOT EXISTS trg_idp_documents_no_update BEFORE UPDATE ON idp_documents
BEGIN SELECT RAISE(ABORT, 'idp_documents là metadata chỉ thêm'); END;
CREATE TRIGGER IF NOT EXISTS trg_idp_documents_no_delete BEFORE DELETE ON idp_documents
BEGIN SELECT RAISE(ABORT, 'idp_documents là metadata chỉ thêm'); END;

-- Ghi chú do người dùng duyệt; tách khỏi dữ liệu nghiệp vụ core và chỉ thêm.
CREATE TABLE IF NOT EXISTS idp_internal_notes (
    id INTEGER PRIMARY KEY,
    code TEXT NOT NULL UNIQUE,
    document_code TEXT NOT NULL REFERENCES idp_documents(code),
    result_code TEXT NOT NULL REFERENCES ai_results(code),
    created_by TEXT NOT NULL,
    note_json TEXT NOT NULL,
    content_sha256 TEXT NOT NULL,
    created_at TEXT NOT NULL,
    UNIQUE(result_code, created_by, content_sha256)
);
CREATE INDEX IF NOT EXISTS ix_idp_internal_notes_document ON idp_internal_notes(document_code, created_at);
CREATE TRIGGER IF NOT EXISTS trg_idp_internal_notes_no_update BEFORE UPDATE ON idp_internal_notes
BEGIN SELECT RAISE(ABORT, 'idp_internal_notes là bản ghi chỉ thêm'); END;
CREATE TRIGGER IF NOT EXISTS trg_idp_internal_notes_no_delete BEFORE DELETE ON idp_internal_notes
BEGIN SELECT RAISE(ABORT, 'idp_internal_notes là bản ghi chỉ thêm'); END;

-- Mỗi lần chạy OCR là một run có version, trạng thái và giới hạn tối đa 3 lần lỗi.
CREATE TABLE IF NOT EXISTS idp_processing_runs (
    id INTEGER PRIMARY KEY,
    code TEXT NOT NULL UNIQUE,
    source_ref TEXT NOT NULL,
    username TEXT NOT NULL,
    request_key TEXT,
    request_fingerprint TEXT,
    prompt_version TEXT NOT NULL,
    rule_version TEXT NOT NULL,
    attempt_no INTEGER NOT NULL CHECK (attempt_no BETWEEN 1 AND 3),
    status TEXT NOT NULL CHECK (status IN ('RUNNING', 'SUCCEEDED', 'FAILED')),
    result_code TEXT REFERENCES ai_results(code),
    error_code TEXT,
    created_at TEXT NOT NULL,
    finished_at TEXT
);
CREATE INDEX IF NOT EXISTS ix_idp_processing_runs_source ON idp_processing_runs(source_ref, username, id);
CREATE UNIQUE INDEX IF NOT EXISTS ux_idp_processing_runs_idempotency ON idp_processing_runs(username, request_key)
    WHERE request_key IS NOT NULL;
CREATE TRIGGER IF NOT EXISTS trg_idp_processing_runs_terminal_update
BEFORE UPDATE ON idp_processing_runs WHEN OLD.status <> 'RUNNING'
BEGIN SELECT RAISE(ABORT, 'IDP run terminal state is immutable'); END;

-- ===================== AI5: WAA-05 đối soát cuối ngày =====================
-- Mỗi lần chạy là một snapshot: thời điểm, phiên bản rule, trạng thái từng nguồn dữ liệu.
CREATE TABLE IF NOT EXISTS waa_recon_runs (
    id INTEGER PRIMARY KEY,
    code TEXT NOT NULL UNIQUE,
    business_date TEXT NOT NULL,
    username TEXT NOT NULL,
    roles TEXT NOT NULL,
    rule_version TEXT NOT NULL,
    trace_code TEXT,
    status TEXT NOT NULL CHECK (status IN ('COMPLETE', 'PARTIAL')),
    sources_json TEXT NOT NULL,
    counts_json TEXT NOT NULL,
    summary_json TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TRIGGER IF NOT EXISTS trg_waa_recon_runs_no_update BEFORE UPDATE ON waa_recon_runs
BEGIN SELECT RAISE(ABORT, 'waa_recon_runs là snapshot chỉ thêm'); END;
CREATE TRIGGER IF NOT EXISTS trg_waa_recon_runs_no_delete BEFORE DELETE ON waa_recon_runs
BEGIN SELECT RAISE(ABORT, 'waa_recon_runs là snapshot chỉ thêm'); END;

-- Ngoại lệ: một (ngày, rule, mã hồ sơ) chỉ có một dòng. Chạy lại không tạo trùng.
CREATE TABLE IF NOT EXISTS waa_recon_issues (
    id INTEGER PRIMARY KEY,
    code TEXT NOT NULL UNIQUE,
    business_date TEXT NOT NULL,
    rule_code TEXT NOT NULL,
    ref_code TEXT NOT NULL,
    owner_role TEXT NOT NULL CHECK (owner_role IN ('SAL', 'DSP', 'WHS', 'FIN', 'MGR')),
    severity TEXT NOT NULL CHECK (severity IN ('HIGH', 'MEDIUM', 'LOW')),
    blocks_close INTEGER NOT NULL CHECK (blocks_close IN (0, 1)),
    title TEXT NOT NULL,
    detail_json TEXT NOT NULL,
    screen TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'OPEN' CHECK (status IN ('OPEN', 'DONE', 'NOT_AN_ISSUE', 'CLEARED')),
    first_run_code TEXT NOT NULL,
    last_run_code TEXT NOT NULL,
    last_seen_at TEXT NOT NULL,
    closed_by TEXT,
    closed_at TEXT,
    close_note TEXT,
    version INTEGER NOT NULL DEFAULT 1,
    UNIQUE (business_date, rule_code, ref_code)
);
CREATE INDEX IF NOT EXISTS ix_waa_recon_issues_day ON waa_recon_issues(business_date, owner_role, status);

-- Lịch sử xử lý từng ngoại lệ, chỉ thêm.
CREATE TABLE IF NOT EXISTS waa_recon_issue_events (
    id INTEGER PRIMARY KEY,
    issue_code TEXT NOT NULL REFERENCES waa_recon_issues(code),
    action TEXT NOT NULL,
    from_status TEXT,
    to_status TEXT NOT NULL,
    note TEXT,
    username TEXT NOT NULL,
    run_code TEXT,
    created_at TEXT NOT NULL
);
CREATE TRIGGER IF NOT EXISTS trg_waa_recon_events_no_update BEFORE UPDATE ON waa_recon_issue_events
BEGIN SELECT RAISE(ABORT, 'waa_recon_issue_events là bản ghi chỉ thêm'); END;
CREATE TRIGGER IF NOT EXISTS trg_waa_recon_events_no_delete BEFORE DELETE ON waa_recon_issue_events
BEGIN SELECT RAISE(ABORT, 'waa_recon_issue_events là bản ghi chỉ thêm'); END;

-- ===================== AI5: WAA-04 phân tích đề nghị thay đổi =====================
-- Cùng người, cùng đơn, cùng nội dung thay đổi và cùng phiên bản dữ liệu thì trả lại kết quả cũ.
CREATE TABLE IF NOT EXISTS waa_change_analyses (
    id INTEGER PRIMARY KEY,
    input_hash TEXT NOT NULL,
    username TEXT NOT NULL,
    order_code TEXT NOT NULL,
    result_code TEXT NOT NULL REFERENCES ai_results(code),
    created_at TEXT NOT NULL,
    UNIQUE (username, input_hash)
);
