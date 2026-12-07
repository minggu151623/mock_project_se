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
  const [chosen, setChosen] = useState(null);
  const [catalogError, setCatalogError] = useState(false);

  useEffect(() => {
    let alive = true;
    request('/ai/analytics/query/metrics')
      .then(data => { if (alive) setMetrics(data.metrics || []); })
      .catch(() => { if (alive) setCatalogError(true); });
    return () => { alive = false; };
  }, []);

  const chooseMetric = metric => {
    setQuestion(`Cho biết ${metric.title.toLowerCase()}`);
    setChosen(metric);
    setData(null);
    setError(null);
    if (!metric.period) { setStart(''); setEnd(''); }
  };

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
  const candidates = error?.details?.candidates || [];
  const options = error?.details?.metric_options || [];
  const invalid = field => error?.details?.field === field || error?.details?.fields?.includes(field);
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
          <input className="grow" value={question} onChange={e => { setQuestion(e.target.value); setChosen(null); }}
                 aria-invalid={Boolean(invalid('question'))}
                 placeholder={example} minLength={5} maxLength={500} required />
        </label>
        {metrics.length > 0 && (
          <label className="field">
            <span className="label">Chọn chỉ số để hỏi</span>
            <select value={chosen?.metric || ''} disabled={busy} onChange={event => {
              const metric = metrics.find(item => item.metric === event.target.value);
              if (metric) chooseMetric(metric); else setChosen(null);
            }}><option value="">Chọn chỉ số trong quyền của bạn</option>{metrics.map(metric => <option key={metric.metric} value={metric.metric}>{metric.title}{metric.period ? ' (theo kỳ)' : ''}</option>)}</select>
          </label>
        )}
        {catalogError && <p className="muted">Chưa tải được danh sách chỉ số. Bạn vẫn có thể nhập câu hỏi để tra cứu.</p>}
        {chosen && <p><strong>{chosen.title}:</strong> {chosen.definition} {chosen.time_scope}
          {!chosen.period && ' Khi chọn chỉ số này, khoảng ngày được xóa để tra cứu số liệu hiện tại.'}</p>}
        <div className="toolbar">
          <label>Ngày bắt đầu <input type="date" value={start} aria-invalid={Boolean(invalid('start'))}
            style={invalid('start') ? { borderColor: '#b91c1c' } : undefined} onChange={e => setStart(e.target.value)} /></label>
          <label>Ngày kết thúc <input type="date" value={end} aria-invalid={Boolean(invalid('end'))}
            style={invalid('end') ? { borderColor: '#b91c1c' } : undefined} onChange={e => setEnd(e.target.value)} /></label>
          <button className="btn primary" disabled={busy}>{busy ? 'Đang tra cứu…' : 'Hỏi'}</button>
        </div>
      </form>
      <FallbackNotice error={error} />
      {candidates.length > 0 && <section className="card" aria-label="Làm rõ chỉ số">
        <h2>Chọn chỉ số bạn muốn hỏi</h2>
        <p>Chọn bên dưới để thay câu hỏi bằng chỉ số cụ thể, kiểm tra khoảng ngày rồi bấm Hỏi.</p>
        {candidates.map(metric => <div key={metric.metric}>
          <button type="button" className="btn ghost small" disabled={busy} onClick={() => chooseMetric(metric)}>
            {metric.title}{metric.period ? ' (theo kỳ)' : ''}
          </button>
          <p>{metric.definition} {metric.time_scope}</p>
        </div>)}
      </section>}
      {options.length > 0 && <section className="card">
        <h2>Các chỉ số tài khoản của bạn hỏi được</h2>
        <div className="toolbar">{options.map(metric => <button key={metric.metric} type="button"
          className="btn ghost small" disabled={busy} title={metric.definition} onClick={() => chooseMetric(metric)}>
          {metric.title}{metric.period ? ' (theo kỳ)' : ''}
        </button>)}</div>
      </section>}
      {suggested?.length > 0 && options.length === 0 && (
        <p className="card">Các chỉ số tài khoản của bạn hỏi được: {suggested.map(titleOf).join(', ')}.</p>
      )}
      {out && <>
        <section className="card" aria-live="polite">
          <h2>{out.title}</h2>
          <p><strong>{Number(out.value).toLocaleString('vi-VN')}{out.metric === 'receivables_balance' || out.metric === 'payments_period' ? ' VND' : ''}</strong></p>
          <p>Cách hiểu: {out.interpretation}</p>
          <p>Định nghĩa: {out.definition}</p>
          <p className="muted">{out.time_scope}</p>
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
