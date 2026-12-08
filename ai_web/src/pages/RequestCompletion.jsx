// WAA-01: Agent hoàn thiện yêu cầu dịch vụ. Agent chạy từng bước, dừng khi cần SAL; chỉ đề xuất ghi, SAL xác nhận.
import { Fragment, useEffect, useState } from 'react';
import { ai, request } from '../api.js';
import { linkedRecord, requestContext } from '../workspace/recordContext';
import AgentProgress, { useAgentEvents } from '../components/AgentProgress.jsx';
import FallbackNotice from '../components/FallbackNotice.jsx';
import PendingActionCard from '../components/PendingActionCard.jsx';
import ReviewPanel from '../components/ReviewPanel.jsx';
import ScreenLink from '../components/ScreenLink.jsx';
import TraceViewer from '../components/TraceViewer.jsx';

const STEPS = {
  get_request: 'Đọc yêu cầu có sẵn', find_similar_requests: 'Kiểm tra yêu cầu tương tự',
  extract_request: 'Chuẩn hóa, phân loại, trích xuất', check_required: 'Kiểm tra trường bắt buộc',
  lookup_policy: 'Tra quy trình tiếp nhận', prepare_questions: 'Soạn câu hỏi và tóm tắt', save_draft: 'Lưu bản nháp',
};
const SERVICE = { TRANSPORT: 'Vận tải', RENTAL: 'Thuê xe', WAREHOUSE: 'Kho trung chuyển', UNKNOWN: 'Chưa xác định' };
const REASONS = { SAME_PHONE: 'cùng số điện thoại', SAME_EMAIL: 'cùng email', SAME_CUSTOMER: 'cùng khách hàng' };
const fmt = v => new Date(v).toLocaleString('vi-VN', { timeZone: 'Asia/Ho_Chi_Minh' });

export default function RequestCompletion() {
  const [form, setForm] = useState({ request_code: linkedRecord('REQ'), name: '', contact_name: '', phone: '', email: '', message: '' });
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);
  const progress = useAgentEvents();
  const [source, setSource] = useState({ loading: Boolean(linkedRecord('REQ')) });
  useEffect(() => {
    const code = linkedRecord('REQ');
    if (!code) return;
    let active = true;
    request(`/api/sales/requests/${encodeURIComponent(code)}`).then(record => {
      if (active) { setForm(requestContext(record)); setSource({ loading: false, code }); }
    }, error => { if (active) { setError(error); setSource({ loading: false }); } });
    return () => { active = false; };
  }, []);
  const set = key => e => setForm({ ...form, [key]: e.target.value });

  const run = async (ignoreDuplicates = false) => {
    setBusy(true);
    setError(null);
    progress.reset();
    try {
      const contact = Object.fromEntries(['name', 'contact_name', 'phone', 'email']
        .map(k => [k, form[k].trim()]).filter(([, v]) => v));
      const body = { message: form.message, contact, ignore_duplicates: ignoreDuplicates };
      if (form.request_code.trim()) body.request_code = form.request_code.trim().toUpperCase();
      setData(await ai.requestCompleteStream(body, progress.onEvent));
    } catch (err) {
      setError(err);
      setData(null);
    } finally {
      setBusy(false);
    }
  };
  const submit = e => { e.preventDefault(); run(false); };

  const review = data?.result?.output;
  const doneSteps = data?.completed_steps || error?.details?.completed_steps || [];

  return (
    <div>
      <div>
        <h1>Hoàn thiện yêu cầu dịch vụ</h1>
        <p className="subtitle">Agent kiểm tra trùng, phân tích nội dung, tra quy trình và soạn câu hỏi làm rõ. Agent không tạo yêu cầu, không báo giá, không tạo đơn; mọi thao tác ghi chờ SAL xác nhận.</p>
      </div>
      {source.loading && <p role="status">Đang đọc hồ sơ yêu cầu từ cổng nghiệp vụ…</p>}
      {source.code && <p className="aiw-inline-ref" role="status">Đã lấy dữ liệu từ {source.code}. Bạn có thể sửa nội dung trước khi chạy trợ lý.</p>}
      <form className="card" onSubmit={submit}>
        <fieldset disabled={source.loading} style={{border: 0, padding: 0, margin: 0, minWidth: 0}}>
        <div className="form-grid">
          <label>Mã yêu cầu có sẵn (nếu có)
            <input placeholder="REQ-000001" value={form.request_code} onChange={set('request_code')}
                   pattern="[Rr][Ee][Qq]-\d{6}" />
          </label>
          <label>Tên khách / công ty<input value={form.name} onChange={set('name')} /></label>
          <label>Người liên hệ<input value={form.contact_name} onChange={set('contact_name')} /></label>
          <label>Số điện thoại<input value={form.phone} onChange={set('phone')} /></label>
          <label>Email<input type="email" value={form.email} onChange={set('email')} /></label>
          <label>Nội dung khách gửi
            <textarea rows={5} value={form.message} onChange={set('message')} maxLength={5000} required
                      placeholder="Ví dụ: Cần giao 1,2 tấn linh kiện từ Cảng Cát Lái đến KCN Tân Bình sáng 25/12." />
          </label>
        </div>
        <div className="actions"><button className="btn primary" disabled={busy}>{busy ? 'Agent đang chạy…' : 'Chạy Agent'}</button></div>
      </fieldset></form>
      <AgentProgress events={progress.events} running={busy} />
      <FallbackNotice error={error} />
      {error?.code === 'AGENT_INCOMPLETE' && (
        <p className="hint">Tiến độ đã lưu ({doneSteps.map(s => STEPS[s] || s).join(' → ') || 'chưa xong bước nào'}). Bấm "Chạy Agent" lại với cùng nội dung để chạy tiếp, hoặc xử lý thủ công trên cổng nội bộ.</p>
      )}

      {data && (
        <>
          <section className="card">
            <header className="card-head">
              <h3>Các bước Agent đã chạy</h3>
              {data.links.request && <ScreenLink screen={data.links.request}>Mở yêu cầu trên cổng nội bộ</ScreenLink>}
            </header>
            <ol className="list">
              {data.completed_steps.map(s => <li key={s}>{STEPS[s] || s} <span className="chip chip-done">Xong</span></li>)}
            </ol>
          </section>

          {data.stage === 'DUPLICATE_REVIEW' && (
            <section className="card">
              <div className="banner banner-high"><strong>Có yêu cầu tương tự đang mở</strong><span>Agent dừng để SAL xem trước.</span></div>
              <ul className="list">
                {data.similar_requests.map(r => (
                  <li key={r.code}><span className="code">{r.code}</span> · {SERVICE[r.service_type]} · {r.status} · tạo {fmt(r.created_at)} · {r.reasons.map(x => REASONS[x] || x).join(', ')}</li>
                ))}
              </ul>
              <div className="actions">
                <button className="btn primary" disabled={busy} onClick={() => run(true)}>Không phải trùng, chạy tiếp</button>
                <span className="small muted">Nếu là trùng, cập nhật yêu cầu cũ trên cổng nội bộ thay vì tạo mới.</span>
              </div>
            </section>
          )}

          {review && (
            <>
              <div className={`banner banner-${data.check.complete ? 'normal' : 'high'}`}>
                <strong>{SERVICE[review.service_type]}</strong>
                <span>{data.check.complete ? 'Đủ trường bắt buộc' : `Thiếu ${data.check.missing_fields.length} trường bắt buộc`}</span>
                <span>Ưu tiên: {review.priority.level}</span>
              </div>
              <div className="row2">
                <section className="card">
                  <h3>Trường đã trích</h3>
                  <dl className="kv">
                    {Object.entries(review.extracted_fields).map(([k, v]) => (
                      <Fragment key={k}><dt>{k}</dt><dd>{typeof v.value === 'object' ? JSON.stringify(v.value) : String(v.value)} <span className="muted small">· “{v.source_text}”</span></dd></Fragment>
                    ))}
                  </dl>
                  {data.check.missing_fields.length > 0 && <p className="hint">Còn thiếu: {data.check.missing_fields.join(', ')}</p>}
                  {data.similar_requests.length > 0 && (
                    <p className="small">Yêu cầu tương tự SAL đã xem: {data.similar_requests.map(r => r.code).join(', ')}</p>
                  )}
                </section>
                <section className="card">
                  <h3>Câu hỏi làm rõ</h3>
                  {Object.keys(review.clarification_questions).length === 0 ? <p className="muted">Không cần hỏi thêm.</p> : (
                    <ul className="list">{Object.entries(review.clarification_questions).map(([k, q]) => <li key={k}>{q}</li>)}</ul>
                  )}
                  <div className="label">Quy trình tham chiếu</div>
                  <ul className="list">
                    {data.policy.items.map((d, i) => <li key={i}><span className="code">{d.doc_code}</span> v{d.version} · {d.title}{d.section_title ? ` · ${d.section_title}` : ''}</li>)}
                  </ul>
                </section>
              </div>
              <ReviewPanel result={data.result} editable={['handoff_summary']}
                           labels={{ handoff_summary: 'Tóm tắt bàn giao' }}
                           onUpdated={result => setData({ ...data, result })} />
              {data.pending_action ? <PendingActionCard action={data.pending_action} /> : (
                <p className="hint">Chưa có đề xuất ghi: cần bổ sung thông tin hoặc yêu cầu đang ở trạng thái không ghi phần làm rõ.</p>
              )}
            </>
          )}
          <TraceViewer code={data.trace_code} />
        </>
      )}
    </div>
  );
}
