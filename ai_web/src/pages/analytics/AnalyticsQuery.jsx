import { useState } from 'react';
import { ai } from '../../api.js';
import FallbackNotice from '../../components/FallbackNotice.jsx';

export default function AnalyticsQuery() {
  const [question, setQuestion] = useState('');
  const [start, setStart] = useState('');
  const [end, setEnd] = useState('');
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);
  const [correction, setCorrection] = useState('');

  const ask = async event => {
    event.preventDefault();
    setBusy(true);
    setError(null);
    setData(null);
    try {
      setData(await ai.analyticsQuery(question.trim(), start, end));
      setCorrection('');
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  };
  const feedback = async decision => {
    setBusy(true);
    setError(null);
    try {
      const result = await ai.feedback(data.result.code, {
        decision, result_version: data.result.result_version,
        corrected: decision === 'EDIT' ? { interpretation: correction.trim() } : undefined,
      });
      setData({ result });
    } catch (e) { setError(e); } finally { setBusy(false); }
  };
  const out = data?.result.output;
  return (
    <div>
      <h1>Hỏi số liệu vận hành</h1>
      <p className="muted">Hỏi một chỉ số dashboard mỗi lần. Câu hỏi theo kỳ cần khoảng ngày; số liệu hiện tại không lọc theo ngày.</p>
      <form onSubmit={ask} className="card">
        <label className="field">
          <span className="label">Câu hỏi</span>
          <input className="grow" value={question} onChange={e => setQuestion(e.target.value)}
                 placeholder="Ví dụ: Có bao nhiêu chuyến quá hạn?" minLength={5} maxLength={500} required />
        </label>
        <div className="toolbar">
          <label>Ngày bắt đầu <input type="date" value={start} onChange={e => setStart(e.target.value)} /></label>
          <label>Ngày kết thúc <input type="date" value={end} onChange={e => setEnd(e.target.value)} /></label>
          <button className="btn primary" disabled={busy}>{busy ? 'Đang tra cứu…' : 'Hỏi'}</button>
        </div>
      </form>
      <FallbackNotice error={error} />
      {error && !error.isFallback && <p role="alert" className="card">{error.message}</p>}
      {out && <>
        <section className="card" aria-live="polite">
          <h2>{out.title}</h2>
          <p><strong>{Number(out.value).toLocaleString('vi-VN')}{out.metric === 'receivables_balance' || out.metric === 'payments_period' ? ' VND' : ''}</strong></p>
          <p>Cách hiểu: {out.interpretation}</p>
          <p className="muted">Bộ lọc: {out.start ? `${out.start} đến ${out.end}` : 'số liệu hiện tại'} · Thời điểm tra cứu: {out.updated_at}</p>
          <p className="muted">Nguồn: <code>{out.source}</code> · Chỉ số: <code>{out.metric}</code></p>
          {out.items?.length > 0 && <details><summary>Xem {out.items.length} dòng đầu (tổng {out.total})</summary>
            <pre className="pre">{JSON.stringify(out.items, null, 2)}</pre></details>}
        </section>
        <section className="card">
          <h3>Đánh giá cách hiểu của AI</h3>
          <p className="muted">Số liệu lấy từ hệ thống nghiệp vụ. Bạn có thể góp ý nếu AI chọn sai chỉ số.</p>
          {data.result.status === 'PROPOSED' ? <>
            <label>Sửa cách hiểu <input value={correction} maxLength={250}
              onChange={e => setCorrection(e.target.value)} placeholder="Nhập cách hiểu đúng nếu cần sửa" /></label>
            <div className="actions">
              <button className="btn primary" disabled={busy} onClick={() => feedback('ACCEPT')}>Đúng</button>
              <button className="btn ghost" disabled={busy || !correction.trim()} onClick={() => feedback('EDIT')}>Gửi bản sửa</button>
              <button className="btn danger" disabled={busy} onClick={() => feedback('REJECT')}>Sai</button>
            </div>
          </> : <p>Đã ghi nhận phản hồi: {data.result.status}.</p>}
        </section>
      </>}
    </div>
  );
}
