// WAA-03: tiếp nhận và phân luồng khiếu nại. AI phân loại, gợi ý bộ phận và soạn phản hồi nháp; người tiếp nhận quyết định.
import { useState } from 'react';
import { ai } from '../api.js';
import AgentProgress, { useAgentEvents } from '../components/AgentProgress.jsx';
import FallbackNotice from '../components/FallbackNotice.jsx';
import ReviewPanel from '../components/ReviewPanel.jsx';
import RuleCites from '../components/RuleCites.jsx';
import ScreenLink from '../components/ScreenLink.jsx';
import TraceViewer from '../components/TraceViewer.jsx';

const URGENCY = { URGENT: 'Khẩn', HIGH: 'Cao', NORMAL: 'Thông thường' };
const URGENCY_CLASS = { URGENT: 'critical', HIGH: 'high', NORMAL: 'normal' };
const URGENT_REASONS = {
  SAFETY: 'An toàn người hoặc phương tiện', LEGAL_THREAT: 'Khách nêu kiện tụng, cơ quan chức năng hoặc báo chí',
  PERSONAL_DATA: 'Liên quan dữ liệu cá nhân', CARGO_LOSS: 'Mất hoặc thất lạc hàng',
  ONGOING_OPERATION_TIME_CRITICAL: 'Việc đang thực hiện và khách cần xử lý ngay',
};
const REVIEW_REASONS = { COMPENSATION: 'Yêu cầu bồi thường hoặc hoàn tiền', LEGAL: 'Pháp lý', PERSONAL_DATA: 'Dữ liệu cá nhân' };
const SENTIMENT = { NEUTRAL: 'Bình thường', NEGATIVE: 'Bức xúc', ABUSIVE: 'Lời lẽ nặng' };
const RECORD_STATUS = {
  OK: null, NONE: 'Chưa có mã hồ sơ. Cần xác định hồ sơ để kiểm tra dữ liệu.',
  OUT_OF_SCOPE: 'Bạn không có quyền xem hồ sơ này. Bộ phận nhận việc sẽ kiểm tra.',
  NOT_FOUND: 'Không tìm thấy hồ sơ với mã đã nhập.',
};
const CHANNELS = { PHONE: 'Điện thoại', EMAIL: 'Email', WEBSITE: 'Website', IN_PERSON: 'Trực tiếp', OTHER: 'Khác' };
const fmt = v => new Date(v).toLocaleString('vi-VN', { timeZone: 'Asia/Ho_Chi_Minh' });

export default function ComplaintTriage() {
  const [related, setRelated] = useState('');
  const [channel, setChannel] = useState('PHONE');
  const [text, setText] = useState('');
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
      const body = { description: text, channel };
      if (related.trim()) body.related_code = related.trim().toUpperCase();
      setData(await ai.complaintAnalyzeStream(body, progress.onEvent));
    } catch (err) {
      setError(err);
    } finally {
      setBusy(false);
    }
  };

  const out = data?.result.output;
  const a = out?.assessment;
  const copy = async () => {
    await navigator.clipboard.writeText(data.result.output.reply_draft);
    setCopied(true);
    setTimeout(() => setCopied(false), 1500);
  };

  return (
    <div>
      <div>
        <h1>Tiếp nhận và phân luồng khiếu nại</h1>
        <p className="subtitle">AI không kết luận khách đúng hay sai, không tính bồi thường và không tự gửi phản hồi. Bồi thường, pháp lý và dữ liệu cá nhân luôn cần MGR review.</p>
      </div>
      <form className="card" onSubmit={run}>
        <div className="form-grid">
          <label>Mã hồ sơ liên quan (nếu có)
            <input placeholder="ORD-000001, TRP-…, RNT-…, LOT-…, REQ-…" value={related}
                   onChange={e => setRelated(e.target.value)} pattern="(ORD|REQ|TRP|RNT|LOT|ord|req|trp|rnt|lot)-\d{6}" />
          </label>
          <label>Kênh nhận
            <select value={channel} onChange={e => setChannel(e.target.value)}>
              {Object.entries(CHANNELS).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
            </select>
          </label>
          <label>Nội dung khiếu nại
            <textarea rows={5} value={text} onChange={e => setText(e.target.value)} minLength={10} maxLength={3000}
                      placeholder="Dán nguyên văn nội dung khách gửi hoặc ghi lại cuộc gọi." required />
          </label>
        </div>
        <div className="actions"><button className="btn primary" disabled={busy}>{busy ? 'Đang phân luồng…' : 'Phân luồng khiếu nại'}</button></div>
      </form>
      <AgentProgress events={progress.events} running={busy} />
      <FallbackNotice error={error} />

      {a && (
        <>
          <div className={`banner banner-${URGENCY_CLASS[a.urgency]}`}>
            <strong>{URGENCY[a.urgency]}</strong>
            <span>Chủ đề: {a.topic_label}</span>
            <span>Chuyển cho: {a.route_to.join(' → ')}</span>
            {a.mgr_review_required && <span className="chip chip-critical">Cần MGR review</span>}
            <span className="small">Rule {a.rule_version}</span>
          </div>
          {a.urgency_reasons.length > 0 && (
            <p className="small">Lý do khẩn: {a.urgency_reasons.map(r => URGENT_REASONS[r] || r).join('; ')}.</p>
          )}
          {a.mgr_review_reasons.length > 0 && (
            <p className="small">Lý do cần MGR review: {a.mgr_review_reasons.map(r => REVIEW_REASONS[r] || r).join('; ')}.</p>
          )}
          {RECORD_STATUS[out.record_status] && <p className="hint">{RECORD_STATUS[out.record_status]}</p>}

          <section className="card">
            <header className="card-head">
              <h3>Checklist xử lý</h3>
              {out.links.record && <ScreenLink screen={out.links.record}>Mở hồ sơ trên cổng nội bộ</ScreenLink>}
            </header>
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
              <h3>Dữ kiện trích từ nội dung</h3>
              {out.facts.facts.length === 0 && <p className="muted">Không trích được dữ kiện có nguồn.</p>}
              <ul className="list">
                {out.facts.facts.map((f, i) => (
                  <li key={i}>{f.summary}<div className="quote">“{f.source_text}”</div></li>
                ))}
              </ul>
              {out.facts.dropped_facts > 0 && (
                <p className="hint">Đã bỏ {out.facts.dropped_facts} dữ kiện không có đoạn nguồn trong nội dung.</p>
              )}
              <p className="small">Cảm xúc: {SENTIMENT[a.sentiment]}. {a.tone_note}</p>
            </section>
            <section className="card">
              <h3>Mốc thời gian từ hồ sơ</h3>
              {out.timeline.length === 0 ? <p className="muted">Không có mốc (chưa có hồ sơ hoặc không xem được).</p> : (
                <ul className="list">
                  {out.timeline.map((e, i) => <li key={i}><span className="code">{fmt(e.at)}</span> · {e.event}</li>)}
                </ul>
              )}
            </section>
          </div>

          <section className="card">
            <h3>Tài liệu liên quan</h3>
            <RuleCites cites={out.documents} title="Chính sách đang áp dụng" />
            <p className="hint">{out.policy_gap}</p>
          </section>

          <ReviewPanel result={data.result} editable={['reply_draft']}
                       labels={{ reply_draft: 'Phản hồi nháp gửi khách' }}
                       onUpdated={result => setData({ ...data, result })} />
          <div className="actions">
            <button className="btn ghost small" onClick={copy}>{copied ? 'Đã sao chép' : 'Sao chép phản hồi'}</button>
            <span className="small muted">Trích xuất: {out.modes.extract === 'AI' ? 'AI' : 'rule dự phòng'} · Bản nháp: {out.modes.draft === 'AI' ? 'AI' : 'mẫu dựng bằng code'}</span>
          </div>
          <TraceViewer code={out.trace_code} />
        </>
      )}
    </div>
  );
}
