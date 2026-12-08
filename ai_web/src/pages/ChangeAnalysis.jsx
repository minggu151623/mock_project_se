import { linkedRecord } from '../workspace/recordContext';
// WAA-04: phân tích đề nghị thay đổi. Kết luận và số liệu do rule tính; người có quyền quyết định.
import { useState } from 'react';
import { ai } from '../api.js';
import AgentProgress, { useAgentEvents } from '../components/AgentProgress.jsx';
import FallbackNotice from '../components/FallbackNotice.jsx';
import ReviewPanel from '../components/ReviewPanel.jsx';
import RuleCites from '../components/RuleCites.jsx';
import ScreenLink from '../components/ScreenLink.jsx';
import TraceViewer from '../components/TraceViewer.jsx';

const TYPES = {
  CANCEL: 'Hủy đơn', RESCHEDULE: 'Đổi thời gian', CHANGE_ADDRESS: 'Đổi địa điểm',
  CHANGE_CARGO: 'Đổi hàng hóa / khối lượng', CHANGE_LINES: 'Đổi dòng hàng gửi kho', OTHER: 'Khác',
};
const money = v => (v == null ? '—' : `${Number(v).toLocaleString('vi-VN')} đ`);
const time = v => (v ? new Date(v).toLocaleString('vi-VN', { timeZone: 'Asia/Ho_Chi_Minh' }) : '—');

export default function ChangeAnalysis() {
  const [form, setForm] = useState({ order_code: linkedRecord('ORD'), change_type: '', description: '', new_start: '', new_end: '' });
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);
  const progress = useAgentEvents();
  const set = key => e => setForm({ ...form, [key]: e.target.value });

  const run = async e => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    setData(null);
    progress.reset();
    try {
      // Giờ nhập không kèm múi giờ: dịch vụ hiểu là giờ Việt Nam.
      setData(await ai.changeAnalyzeStream({
        order_code: form.order_code.trim().toUpperCase(), description: form.description,
        change_type: form.change_type || undefined,
        new_start: form.new_start || undefined, new_end: form.new_end || undefined,
      }, progress.onEvent));
    } catch (err) {
      setError(err);
    } finally {
      setBusy(false);
    }
  };

  const out = data?.result?.output;
  const r = out?.impacts.receivable;
  const sched = out?.impacts.schedule;

  return (
    <div>
      <div>
        <h1>Phân tích đề nghị thay đổi</h1>
        <p className="subtitle">AI không hủy đơn, không tạo phụ phí, không đổi lịch. Kết luận theo rule của hệ thống; người có quyền thao tác trên cổng nội bộ.</p>
      </div>
      <form className="card" onSubmit={run}>
        <div className="form-grid">
          <label>Mã đơn
            <input placeholder="ORD-000001" value={form.order_code} onChange={set('order_code')}
                   pattern="[Oo][Rr][Dd]-\d{6}" required />
          </label>
          <label>Đề nghị của khách
            <textarea rows={3} value={form.description} onChange={set('description')} minLength={3} maxLength={2000} required
                      placeholder="Ví dụ: Khách xin lùi giờ giao sang 14h chiều nay." />
          </label>
          <label>Loại thay đổi
            <select value={form.change_type} onChange={set('change_type')}>
              <option value="">Để AI nhận diện</option>
              {Object.entries(TYPES).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
            </select>
          </label>
          <div className="row2">
            <label>Bắt đầu mới (nếu đổi thời gian)<input type="datetime-local" value={form.new_start} onChange={set('new_start')} /></label>
            <label>Kết thúc mới<input type="datetime-local" value={form.new_end} onChange={set('new_end')} /></label>
          </div>
        </div>
        <div className="actions"><button className="btn primary" disabled={busy}>{busy ? 'Đang phân tích…' : 'Phân tích'}</button></div>
      </form>
      <AgentProgress events={progress.events} running={busy} />
      <FallbackNotice error={error} />

      {data?.need_change_type && (
        <div className="notice notice-warn" role="status">
          <strong>Chưa xác định chắc loại thay đổi.</strong>
          <p>Chọn loại thay đổi trong ô “Loại thay đổi” rồi phân tích lại.
            {data.suggested?.change_type && ` AI gợi ý: ${TYPES[data.suggested.change_type]}.`}</p>
        </div>
      )}

      {out && (
        <>
          <div className={`banner banner-${out.decision.toLowerCase()}`}>
            <strong>{out.decision_label}</strong>
            <span>{TYPES[out.change_type]} · đơn <span className="code">{out.order.code}</span> ({out.order.service_type}, {out.order.status})</span>
            {data.reused && <span className="chip">Kết quả đã có, dữ liệu chưa đổi</span>}
            <ScreenLink screen={out.links.order}>Mở đơn trên cổng nội bộ</ScreenLink>
          </div>
          {out.change.parsed && (
            <p className="small muted">AI nhận diện từ: “{out.change.parsed.source_text}”</p>
          )}
          {out.blocked_reasons.length > 0 && (
            <section className="card">
              <h3>Lý do</h3>
              <ul className="list">{out.blocked_reasons.map((b, i) => <li key={i}>{b}</li>)}</ul>
            </section>
          )}
          <div className="row2">
            <section className="card">
              <h3>Ảnh hưởng (số liệu từ hệ thống)</h3>
              <dl className="kv">
                <dt>Bản ghi vận hành</dt><dd className="code">{out.impacts.operation.code} · {out.impacts.operation.status}</dd>
                <dt>Giá đã chốt</dt><dd>{money(r.quoted_vnd)}</dd>
                <dt>Phụ phí đã duyệt</dt><dd>{money(r.approved_charges_vnd)}</dd>
                <dt>Đã thu</dt><dd>{money(r.amount_paid_vnd)} ({out.impacts.effective_payments} khoản hiệu lực)</dd>
                <dt>Còn phải thu</dt><dd>{money(r.balance_vnd)}</dd>
                <dt>Phụ phí chờ duyệt</dt><dd>{out.impacts.pending_charges.length ? out.impacts.pending_charges.map(c => `${c.code} (${money(c.amount_vnd)})`).join(', ') : 'Không có'}</dd>
                {out.impacts.after_cancel && (<><dt>Sau khi hủy</dt><dd>Phải thu {money(0)}{out.impacts.after_cancel.release_booking ? '; lịch xe được giải phóng' : ''}</dd></>)}
              </dl>
              {sched?.window && (
                <>
                  <div className="label">Lịch trong khung {time(sched.window.start)} – {time(sched.window.end)}</div>
                  {sched.conflicts?.length > 0 ? (
                    <ul className="list">{sched.conflicts.map(c => <li key={c.code}>Chồng với <span className="code">{c.source_code}</span> ({time(c.planned_start)} – {time(c.planned_end)})</li>)}</ul>
                  ) : sched.available_vehicles != null
                    ? <p>{sched.available_vehicles} xe phù hợp đang trống.</p>
                    : <p>Không chồng lịch khác của cùng xe.</p>}
                </>
              )}
              {sched?.note && <p className="muted small">{sched.note}</p>}
            </section>
            <section className="card">
              <h3>Lựa chọn</h3>
              {out.options.length ? <ul className="list">{out.options.map((o, i) => <li key={i}>{o}</li>)}</ul> : <p className="muted">Không có lựa chọn khác.</p>}
              <RuleCites cites={out.rules} title="Rule áp dụng" />
            </section>
          </div>
          <section className="card">
            <h3>Việc cần người có quyền thực hiện</h3>
            <div className="table-wrap">
              <table className="table">
                <thead><tr><th>Việc</th><th>Vai trò</th><th>Bạn có quyền?</th><th>Thực hiện tại</th></tr></thead>
                <tbody>
                  {out.approvals.map((x, i) => (
                    <tr key={i}>
                      <td>{x.action}</td><td>{x.role}</td>
                      <td>{x.user_has_role ? <span className="chip chip-allowed">Có</span> : <span className="chip">Không – chuyển {x.role}</span>}</td>
                      <td><ScreenLink screen={x.screen} /></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </section>
          <ReviewPanel result={data.result} editable={['explanation']} labels={{ explanation: 'Giải thích cho SAL' }}
                       onUpdated={result => setData({ ...data, result })} />
          <p className="small muted">Giải thích: {out.modes.explain === 'AI' ? 'AI viết, đã kiểm số liệu' : 'mẫu dựng bằng code'} · rule {out.rule_version}</p>
          {out.trace_code && <TraceViewer code={out.trace_code} />}
        </>
      )}
    </div>
  );
}
