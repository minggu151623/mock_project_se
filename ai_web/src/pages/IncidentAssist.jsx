import { linkedRecord } from '../workspace/recordContext';
// WAA-02: hỗ trợ xử lý sự cố vận tải. AI chuẩn bị checklist và bản nháp; DSP/MGR quyết định.
import { useState } from 'react';
import { ai } from '../api.js';
import AgentProgress, { useAgentEvents } from '../components/AgentProgress.jsx';
import FallbackNotice from '../components/FallbackNotice.jsx';
import ReviewPanel from '../components/ReviewPanel.jsx';
import RuleCites from '../components/RuleCites.jsx';
import ScreenLink from '../components/ScreenLink.jsx';
import TraceViewer from '../components/TraceViewer.jsx';

const SEVERITY = { CRITICAL: 'Nghiêm trọng', HIGH: 'Cao', NORMAL: 'Thông thường' };
const REASONS = {
  SAFETY: 'An toàn người hoặc phương tiện', CARGO_LOSS: 'Mất hoặc thiếu hàng', CARGO_DAMAGE: 'Hàng hư hỏng',
  COMMITTED_END_AT_RISK: 'Sát hoặc quá hạn cam kết', NEXT_BOOKING_AT_RISK: 'Có thể ảnh hưởng lịch kế tiếp của xe',
};
const TYPES = {
  SAFETY: 'An toàn', LOSS: 'Mất hàng', DAMAGE: 'Hư hỏng hàng', DELIVERY_FAILED: 'Giao không thành công',
  BREAKDOWN: 'Sự cố xe', DELAY: 'Chậm tiến độ', OTHER: 'Khác',
};

export default function IncidentAssist() {
  const [trip, setTrip] = useState(() => linkedRecord('TRP'));
  const [text, setText] = useState('');
  const [evidence, setEvidence] = useState('');
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);
  const progress = useAgentEvents();
  const [copied, setCopied] = useState(false);

  const run = async e => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    setData(null);
    progress.reset();
    try {
      const body = { trip_code: trip.trim().toUpperCase(), description: text };
      const ev = evidence.trim().toUpperCase();
      if (ev) body[ev.startsWith('IDP-') ? 'document_code' : 'attachment_code'] = ev;
      // Nhận từng bước của Agent ngay khi chạy để người dùng thấy Agent đang làm gì.
      setData(await ai.incidentAnalyzeStream(body, progress.onEvent));
    } catch (err) {
      setError(err);
    } finally {
      setBusy(false);
    }
  };

  const out = data?.result.output;
  const a = out?.assessment;
  const report = out?.report;
  const copy = async () => {
    await navigator.clipboard.writeText(data.result.output.customer_message_draft);
    setCopied(true);
    setTimeout(() => setCopied(false), 1500);
  };

  return (
    <div>
      <div>
        <h1>Hỗ trợ xử lý sự cố vận tải</h1>
        <p className="subtitle">AI không kết luận lỗi hay bồi thường, không đổi trạng thái, xe hoặc lịch. Thông báo chỉ là bản nháp; hệ thống không tự gửi.</p>
      </div>
      <form className="card" onSubmit={run}>
        <div className="form-grid">
          <label>Mã chuyến
            <input placeholder="TRP-000001" value={trip} onChange={e => setTrip(e.target.value)}
                   pattern="[Tt][Rr][Pp]-\d{6}" required />
          </label>
          <label>Chứng từ cần tóm tắt (nếu có)
            <input placeholder="ATT-000001 (tệp trên hệ thống) hoặc IDP-000001 (chứng từ đã tải lên AI)" value={evidence}
                   onChange={e => setEvidence(e.target.value)} pattern="([Aa][Tt][Tt]|[Ii][Dd][Pp])-\d{6}" />
          </label>
          <label>Mô tả sự cố
            <textarea rows={4} value={text} onChange={e => setText(e.target.value)} minLength={10} maxLength={3000}
                      placeholder="Ví dụ: 10h15 xe chết máy ở Long Thành, đang chờ cứu hộ, có thể trễ 2 tiếng." required />
          </label>
        </div>
        <div className="actions"><button className="btn primary" disabled={busy}>{busy ? 'Đang chuẩn bị…' : 'Phân tích sự cố'}</button></div>
      </form>
      <AgentProgress events={progress.events} running={busy} />
      {/* Câu hỏi khi Agent cần người dùng kiểm tra lại (ASK_USER) hiện ở cuối khung tiến trình. */}
      <FallbackNotice error={error} />

      {a && (
        <>
          <div className={`banner banner-${a.severity.toLowerCase()}`}>
            <strong>{SEVERITY[a.severity]}</strong>
            <span>Loại: {TYPES[a.incident_type]}</span>
            <span>Chuyển cho: {a.route_to.join(' → ')}</span>
            {a.escalate && <span className="chip chip-critical">Báo ngay MGR</span>}
            <span className="small">Rule {a.rule_version}</span>
          </div>
          {a.reasons.length > 0 && (
            <p className="small">Lý do: {a.reasons.map(r => REASONS[r] || r).join('; ')}.</p>
          )}
          {out.warnings?.length > 0 && (
            <div className="notice notice-warn" role="status">
              <strong>Agent đã bỏ qua bước không bắt buộc bị lỗi</strong>
              <ul className="list">{out.warnings.map((w, i) => <li key={i}>{w}</li>)}</ul>
            </div>
          )}

          <section className="card">
            <header className="card-head"><h3>Checklist xử lý</h3><ScreenLink screen={out.links.trip}>Mở chuyến trên cổng nội bộ</ScreenLink></header>
            <ol className="list">
              {a.checklist.map((s, i) => (
                <li key={i}>
                  <div>{s.step} {s.required ? <span className="chip chip-open">Bắt buộc</span> : <span className="chip">Nếu cần</span>} <span className="muted small">· {s.owner}</span></div>
                  <RuleCites cites={s.cites} />
                </li>
              ))}
            </ol>
          </section>

          <div className="row2">
            <section className="card">
              <h3>Dữ kiện trích từ mô tả</h3>
              {out.facts.facts.length === 0 && <p className="muted">Không trích được dữ kiện có nguồn.</p>}
              <ul className="list">
                {out.facts.facts.map((f, i) => (
                  <li key={i}>{f.summary}<div className="quote">“{f.source_text}”</div></li>
                ))}
              </ul>
              {out.facts.dropped_facts > 0 && (
                <p className="hint">Đã bỏ {out.facts.dropped_facts} dữ kiện không có đoạn nguồn trong mô tả.</p>
              )}
            </section>
            <section className="card">
              <h3>Dữ liệu và chứng từ còn thiếu</h3>
              {a.missing.length === 0 ? <p className="muted">Không thiếu.</p> : (
                <ul className="list">{a.missing.map((m, i) => <li key={i}>{m.item} <span className="code muted">{m.cite.ref}</span></li>)}</ul>
              )}
              {a.next_bookings_at_risk.length > 0 && (
                <>
                  <div className="label">Lịch kế tiếp của xe có thể bị ảnh hưởng</div>
                  <ul className="list">
                    {a.next_bookings_at_risk.map(b => (
                      <li key={b.code}><span className="code">{b.code}</span> · {b.source_code} · bắt đầu {new Date(b.planned_start).toLocaleString('vi-VN', { timeZone: 'Asia/Ho_Chi_Minh' })}</li>
                    ))}
                  </ul>
                </>
              )}
            </section>
          </div>

          {(out.evidence_summary || out.sop?.items?.length > 0) && (
            <div className="row2">
              {out.evidence_summary && (
                <section className="card">
                  <h3>Tóm tắt chứng từ (AI3)</h3>
                  {out.evidence_summary.status === 'OK' ? (
                    <>
                      <p className="small">Loại: {out.evidence_summary.document_type} · kết quả <span className="code">{out.evidence_summary.result_code}</span></p>
                      {out.evidence_summary.summary_points.length === 0 ? <p className="muted">Không có ý tóm tắt.</p> : (
                        <ul className="list">{out.evidence_summary.summary_points.map((p, i) => <li key={i}>{p.text || JSON.stringify(p)}</li>)}</ul>
                      )}
                      {out.evidence_summary.unreadable_fields.length > 0 && <p className="hint">{out.evidence_summary.unreadable_fields.join('; ')}</p>}
                    </>
                  ) : <p className="hint">Chưa tóm tắt được chứng từ: {out.evidence_summary.reason}</p>}
                </section>
              )}
              {out.sop?.items?.length > 0 && (
                <section className="card">
                  <h3>Đoạn quy trình liên quan (OKA)</h3>
                  <ul className="list">
                    {out.sop.items.map((d, i) => <li key={i}><span className="code">{d.doc_code}</span> v{d.version} · {d.section_title}<div className="quote">{d.excerpt}</div></li>)}
                  </ul>
                </section>
              )}
            </div>
          )}

          <section className="card">
            <header className="card-head"><h3>Biên bản nháp ({report.template})</h3><span className="chip chip-open">{report.status}</span></header>
            <dl className="kv">
              <dt>Chuyến / đơn</dt><dd className="code">{report.trip_code} · {report.order_code}</dd>
              <dt>Xe</dt><dd>{report.vehicle_plate || '—'}</dd>
              <dt>Trạng thái chuyến</dt><dd>{report.trip_status}</dd>
              <dt>Thời điểm</dt><dd>{report.occurred_at}</dd>
              <dt>Địa điểm</dt><dd>{report.location}</dd>
              <dt>Diễn biến</dt><dd>{report.event_narrative}</dd>
              <dt>Hàng hóa</dt><dd>{report.cargo.description} · {report.cargo.weight_kg} kg · ảnh hưởng: {report.cargo.affected}</dd>
              <dt>Bằng chứng đã có</dt><dd>{report.evidence_count} tệp</dd>
              <dt>Biện pháp đã làm</dt><dd>{report.actions_taken}</dd>
              <dt>Quyết định</dt><dd>{report.decision}</dd>
              <dt>Người lập</dt><dd>{report.prepared_by}</dd>
            </dl>
            <RuleCites cites={report.document_sources} title="Khuôn biên bản" />
            {out.missing_documents.length > 0 && (
              <p className="hint">Chưa có tài liệu ACTIVE: {out.missing_documents.join(', ')}. Checklist đang dựa trên SRS và rule đề xuất, chờ Process Owner chốt.</p>
            )}
          </section>

          <ReviewPanel result={data.result} editable={['customer_message_draft']}
                       labels={{ customer_message_draft: 'Thông báo nháp gửi khách' }}
                       onUpdated={result => setData({ ...data, result })} />
          <div className="actions">
            <button className="btn ghost small" onClick={copy}>{copied ? 'Đã sao chép' : 'Sao chép thông báo'}</button>
            <span className="small muted">Trích xuất: {out.modes.extract === 'AI' ? 'AI' : 'rule dự phòng'} · Bản nháp: {out.modes.draft === 'AI' ? 'AI' : 'mẫu dựng bằng code'}</span>
          </div>
          <TraceViewer code={out.trace_code} />
        </>
      )}
    </div>
  );
}
