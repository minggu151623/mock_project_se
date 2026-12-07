import { useEffect, useState } from 'react';
import { ai } from '../../api.js';

const fmt = value => Number(value || 0).toLocaleString('vi-VN');
const version = value => value || 'Chưa ghi nhận (bản cũ)';
const alertLabel = {
  MODEL_ERROR_RATE: 'Tỷ lệ lỗi model vượt ngưỡng',
  MODEL_P95_LATENCY: 'Độ trễ p95 vượt ngưỡng',
  BUSINESS_REJECT_RATE: 'Tỷ lệ phản hồi Từ chối vượt ngưỡng',
};

export default function QualityReport() {
  const [days, setDays] = useState(7);
  const [data, setData] = useState(null);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const [revision, setRevision] = useState(0);
  useEffect(() => {
    let active = true;
    setBusy(true); setError('');
    ai.quality(days).then(value => { if (active) setData(value); },
      err => { if (active) { setError(err.message); setData(null); } })
      .finally(() => { if (active) setBusy(false); });
    return () => { active = false; };
  }, [days, revision]);
  const models = data?.model_rows || [];
  const business = data?.business_rows || [];
  const limits = data?.thresholds;
  return <div>
    <h1>Báo cáo chất lượng AI</h1>
    <p className="muted">Lượt gọi model và phản hồi nghiệp vụ theo tính năng và phiên bản prompt.</p>
    <div className="card toolbar"><label>Khoảng thời gian <select value={days} onChange={event => setDays(Number(event.target.value))}>
      {[1, 7, 14, 30, 90].map(n => <option key={n} value={n}>{n} ngày gần đây</option>)}
    </select></label><button className="btn ghost" disabled={busy} onClick={() => setRevision(n => n + 1)}>Tải lại</button></div>
    {busy && <p>Đang tải báo cáo…</p>}
    {error && <p role="alert" className="notice notice-error">Không tải được báo cáo: {error}</p>}
    {!busy && !error && data && <>
      {!!data.missing_eval.length && <section className="notice notice-error" role="alert">
        <strong>Phiên bản đang dùng chưa có báo cáo đánh giá:</strong>
        <ul>{data.missing_eval.map(row => <li key={`${row.feature}:${row.kind}:${row.version}`}>
          {row.feature} · {row.kind} · {row.version}</li>)}</ul>
      </section>}
      <p className="muted small">p95 là giá trị ở vị trí làm tròn lên của 95% số lượt gọi sau khi sắp xếp độ trễ. Ngưỡng backend: lỗi ≥ {fmt(limits.error_rate * 100)}% khi có ≥ {limits.min_calls} lượt; p95 ≥ {fmt(limits.p95_ms)} ms; từ chối ≥ {fmt(limits.reject_rate * 100)}% khi có ≥ {limits.min_feedback} phản hồi.</p>
      <section className="card"><h2>Chất lượng model</h2>
        {!models.length ? <p>Chưa có lượt gọi model trong kỳ.</p> : <div className="table-wrap"><table className="table">
          <thead><tr><th>Tính năng</th><th>Model</th><th>Prompt</th><th>Lượt / lỗi</th><th>Token vào / ra</th><th>Chi phí ước tính</th><th>p95</th><th>Cảnh báo</th></tr></thead>
          <tbody>{models.map(row => <tr key={`${row.feature}:${row.model}:${row.prompt_version}`}>
            <td>{row.feature}</td><td>{row.model}</td><td>{version(row.prompt_version)}</td>
            <td>{fmt(row.calls)} / {fmt(row.errors)}</td><td>{fmt(row.input_tokens)} / {fmt(row.output_tokens)}</td>
            <td>${((row.cost_micro_usd || 0) / 1_000_000).toFixed(4)}</td>
            <td>{row.p95_latency_ms == null ? '—' : `${fmt(row.p95_latency_ms)} ms`}</td>
            <td>{row.alerts.length ? row.alerts.map(code => alertLabel[code] || code).join(', ') : '—'}</td>
          </tr>)}</tbody></table></div>}
      </section>
      <section className="card"><h2>Phản hồi nghiệp vụ</h2>
        {!business.length ? <p>Chưa có phản hồi trong kỳ; chưa thể đánh giá mức chấp nhận.</p> : <div className="table-wrap"><table className="table">
          <thead><tr><th>Tính năng</th><th>Prompt</th><th>Chấp nhận</th><th>Sửa</th><th>Từ chối</th><th>Cảnh báo</th></tr></thead>
          <tbody>{business.map(row => <tr key={`${row.feature}:${row.prompt_version}`}>
            <td>{row.feature}</td><td>{version(row.prompt_version)}</td><td>{fmt(row.accepted)}</td>
            <td>{fmt(row.edited)}</td><td>{fmt(row.rejected)}</td>
            <td>{row.alerts.length ? row.alerts.map(code => alertLabel[code] || code).join(', ') : '—'}</td>
          </tr>)}</tbody></table></div>}
        <p className="muted small">Mỗi sự kiện phản hồi được đếm một lần; tỷ lệ từ chối không phải độ chính xác của model.</p>
      </section>
    </>}
  </div>;
}
