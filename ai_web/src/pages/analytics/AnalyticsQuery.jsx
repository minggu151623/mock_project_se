import { useEffect, useState } from 'react';
import { ai, request } from '../../api.js';
import FallbackNotice from '../../components/FallbackNotice.jsx';

const formatTime = value => (value
  ? new Date(value).toLocaleString('vi-VN', { timeZone: 'Asia/Ho_Chi_Minh', hour12: false })
  : '—');

export default function AnalyticsQuery() {
  const [question, setQuestion] = useState('');
  const [start, setStart] = useState('');
  const [end, setEnd] = useState('');
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);
  const [correction, setCorrection] = useState('');
  // Danh sách chỉ số lấy từ dashboard của chính tài khoản, khớp với danh sách backend cho phép hỏi.
  const [metrics, setMetrics] = useState([]);

  useEffect(() => {
    let alive = true;
    request('/api/fe2/dashboard')
      .then(data => { if (alive) setMetrics(data.metrics || []); })
      .catch(() => {});
    return () => { alive = false; };
  }, []);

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
  const titleOf = key => metrics.find(m => m.metric === key)?.title || key;
  const suggested = error?.details?.available_metrics;
  // Ví dụ ưu tiên chỉ số hiện tại để câu mẫu hỏi được ngay, không cần chọn ngày.
  const sample = metrics.find(m => !m.period) || metrics[0];
  const example = sample ? `Ví dụ: Cho biết ${sample.title.toLowerCase()}` : 'Hỏi về một chỉ số trên dashboard';
  return (
    <div>
      <h1>Hỏi số liệu vận hành</h1>
      <p className="muted">Hỏi một chỉ số dashboard mỗi lần. Câu hỏi theo kỳ cần khoảng ngày; số liệu hiện tại không lọc theo ngày.</p>
      <form onSubmit={ask} className="card">
        <label className="field">
          <span className="label">Câu hỏi</span>
          <input className="grow" value={question} onChange={e => setQuestion(e.target.value)}
                 placeholder={example} minLength={5} maxLength={500} required />
        </label>
        {metrics.length > 0 && (
          <div className="field">
            <span className="label">Chỉ số bạn hỏi được</span>
            <div className="toolbar">
              {metrics.map(m => (
                <button key={m.metric} type="button" className="btn ghost small"
                        onClick={() => setQuestion(`Cho biết ${m.title.toLowerCase()}`)}>
                  {m.title}{m.period ? ' (theo kỳ)' : ''}
                </button>
              ))}
            </div>
          </div>
        )}
        <div className="toolbar">
          <label>Ngày bắt đầu <input type="date" value={start} onChange={e => setStart(e.target.value)} /></label>
          <label>Ngày kết thúc <input type="date" value={end} onChange={e => setEnd(e.target.value)} /></label>
          <button className="btn primary" disabled={busy}>{busy ? 'Đang tra cứu…' : 'Hỏi'}</button>
        </div>
      </form>
      <FallbackNotice error={error} />
      {suggested?.length > 0 && (
        <p className="card">Các chỉ số tài khoản của bạn hỏi được: {suggested.map(titleOf).join(', ')}.</p>
      )}
      {out && <>
        <section className="card" aria-live="polite">
          <h2>{out.title}</h2>
          <p><strong>{Number(out.value).toLocaleString('vi-VN')}{out.metric === 'receivables_balance' || out.metric === 'payments_period' ? ' VND' : ''}</strong></p>
          <p>Cách hiểu: {out.interpretation}</p>
          <p className="muted">Bộ lọc: {out.start ? `${out.start} đến ${out.end}` : 'số liệu hiện tại'} · Thời điểm tra cứu: {formatTime(out.updated_at)}</p>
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
