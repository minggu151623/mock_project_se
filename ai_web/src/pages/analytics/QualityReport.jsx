import { useEffect, useState } from 'react';
import { ai } from '../../api.js';

const fmt = new Intl.NumberFormat('vi-VN');
const usd = value => `$${(value / 1_000_000).toFixed(4)}`;
const thresholds = { errorRate: 0.05, minCalls: 20, latencyMs: 8000,
  rejectRate: 0.2, minFeedback: 10 };

export function summarize(items, feedbackItems) {
  const features = new Map();
  for (const row of items) {
    const item = features.get(row.feature) || { feature: row.feature, calls: 0, input_tokens: 0,
      output_tokens: 0, cost_micro_usd: 0, errors: 0, max_latency_ms: 0, models: [] };
    for (const key of ['calls', 'input_tokens', 'output_tokens', 'cost_micro_usd', 'errors']) item[key] += row[key] || 0;
    item.max_latency_ms = Math.max(item.max_latency_ms, row.max_latency_ms || 0);
    item.models.push(row.model);
    features.set(row.feature, item);
  }
  // Feedback belongs to a feature. The legacy fields on each model row repeat it.
  for (const row of feedbackItems) {
    const item = features.get(row.feature) || { feature: row.feature, calls: 0, input_tokens: 0,
      output_tokens: 0, cost_micro_usd: 0, errors: 0, max_latency_ms: 0, models: [] };
    item.accepted = row.accepted || 0;
    item.edited = row.edited || 0;
    item.rejected = row.rejected || 0;
    features.set(row.feature, item);
  }
  return [...features.values()].sort((a, b) => a.feature.localeCompare(b.feature));
}

export function alerts(row) {
  const messages = [];
  if (row.calls >= thresholds.minCalls && row.errors / row.calls >= thresholds.errorRate)
    messages.push(`Lỗi ${fmt.format(row.errors)}/${fmt.format(row.calls)} lượt gọi (≥ 5%)`);
  if (row.calls && row.max_latency_ms >= thresholds.latencyMs)
    messages.push(`Có lượt gọi chậm tới ${fmt.format(row.max_latency_ms)} ms (≥ 8.000 ms)`);
  const feedback = (row.accepted || 0) + (row.edited || 0) + (row.rejected || 0);
  if (feedback >= thresholds.minFeedback && (row.rejected || 0) / feedback >= thresholds.rejectRate)
    messages.push(`Từ chối ${fmt.format(row.rejected)}/${fmt.format(feedback)} phản hồi (≥ 20%)`);
  if (!feedback) messages.push('Chưa có phản hồi; chưa thể nhận xét chất lượng từ người dùng');
  else if (feedback < thresholds.minFeedback) messages.push(`Mới có ${fmt.format(feedback)} phản hồi; cần 10 để xét tỷ lệ Từ chối`);
  if (row.calls > 0 && row.calls < thresholds.minCalls)
    messages.push(`Mới có ${fmt.format(row.calls)} lượt gọi; cần 20 để xét tỷ lệ lỗi`);
  return messages;
}

export default function QualityReport() {
  const [days, setDays] = useState(7);
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);
  const [revision, setRevision] = useState(0);
  useEffect(() => {
    let active = true;
    setBusy(true); setError(null);
    ai.usage(days).then(value => { if (active) setData(value); },
      err => { if (active) { setError(err.message); setData(null); } })
      .finally(() => { if (active) setBusy(false); });
    return () => { active = false; };
  }, [days, revision]);

  const rows = data ? summarize(data.items, data.feedback_items) : [];
  const total = rows.reduce((a, r) => ({ calls: a.calls + r.calls, input_tokens: a.input_tokens + r.input_tokens,
    output_tokens: a.output_tokens + r.output_tokens, cost_micro_usd: a.cost_micro_usd + r.cost_micro_usd,
    errors: a.errors + r.errors, max_latency_ms: Math.max(a.max_latency_ms, r.max_latency_ms),
    accepted: a.accepted + (r.accepted || 0), edited: a.edited + (r.edited || 0),
    rejected: a.rejected + (r.rejected || 0) }),
  { calls: 0, input_tokens: 0, output_tokens: 0, cost_micro_usd: 0, errors: 0,
    max_latency_ms: 0, accepted: 0, edited: 0, rejected: 0 });
  const feedbackCount = total.accepted + total.edited + total.rejected;

  return <div>
    <div><h1>Báo cáo chất lượng AI</h1><p className="muted">Mức sử dụng model và phản hồi của người dùng trong khoảng thời gian đã chọn.</p></div>
    <div className="card">
      <div className="toolbar"><label>Khoảng thời gian
        <select value={days} onChange={e => setDays(Number(e.target.value))}>
          {[1, 7, 14, 30, 90].map(n => <option key={n} value={n}>{n} ngày gần đây</option>)}
        </select></label><button className="btn ghost" onClick={() => setRevision(n => n + 1)}>Tải lại</button></div>
      <p className="small muted">Cửa sổ trượt tính từ lúc tải báo cáo. Chi phí chỉ là ước tính theo giá cấu hình, không phải tiền đã thanh toán. Độ trễ là giá trị lớn nhất, không phải trung bình.</p>
    </div>
    {busy && <p>Đang tải báo cáo…</p>}
    {error && <div className="notice notice-error">Không tải được báo cáo: {error}</div>}
    {!busy && !error && data && <>
      {!rows.length ? <div className="notice notice-warn">Chưa có lượt gọi model hoặc phản hồi trong {days} ngày gần đây. Chưa có cơ sở nhận xét chất lượng.</div> : <>
        <div className="stats">
          <div className="stat"><span>Lượt gọi model</span><b>{fmt.format(total.calls)}</b><small>{fmt.format(total.errors)} lỗi</small></div>
          <div className="stat"><span>Token vào / ra</span><b>{fmt.format(total.input_tokens)} / {fmt.format(total.output_tokens)}</b></div>
          <div className="stat"><span>Chi phí ước tính</span><b>{usd(total.cost_micro_usd)}</b></div>
          <div className="stat"><span>Độ trễ lớn nhất</span><b>{total.calls ? `${fmt.format(total.max_latency_ms)} ms` : 'Chưa có'}</b></div>
        </div>
        <div className="card"><h3>Phản hồi người dùng</h3>
          <p>{feedbackCount ? `Chấp nhận ${fmt.format(total.accepted)} · Sửa ${fmt.format(total.edited)} · Từ chối ${fmt.format(total.rejected)}` : 'Chưa có phản hồi'}</p>
          <p className="small muted">Đếm sự kiện phản hồi theo tính năng, mỗi tính năng một lần dù dùng nhiều model. Các phản hồi này không đo độ chính xác của AI.</p>
        </div>
        <div className="card"><h3>Theo tính năng</h3><div className="table-wrap"><table className="table"><thead><tr>
          <th>Tính năng / model</th><th>Lượt gọi / lỗi</th><th>Token vào / ra</th><th>Chi phí ước tính</th><th>Trễ nhất</th><th>Phản hồi</th><th>Cảnh báo</th>
        </tr></thead><tbody>{rows.map(row => {
          const count = (row.accepted || 0) + (row.edited || 0) + (row.rejected || 0);
          return <tr key={row.feature}><td><strong>{row.feature}</strong><br/><span className="small muted">{row.models.length ? [...new Set(row.models)].join(', ') : 'Không có lượt gọi model'}</span></td>
            <td>{fmt.format(row.calls)} / {fmt.format(row.errors)}</td>
            <td>{fmt.format(row.input_tokens)} / {fmt.format(row.output_tokens)}</td>
            <td>{usd(row.cost_micro_usd)}</td><td>{row.calls ? `${fmt.format(row.max_latency_ms)} ms` : '—'}</td>
            <td>{count ? `Chấp nhận ${row.accepted || 0} · Sửa ${row.edited || 0} · Từ chối ${row.rejected || 0}` : 'Chưa có phản hồi'}</td>
            <td>{alerts(row).length ? alerts(row).map(message => <div key={message} className="hint">{message}</div>) : 'Chưa có cảnh báo theo ngưỡng thử nghiệm'}</td>
          </tr>;
        })}</tbody></table></div></div>
      </>}
      <p className="small muted">Ngưỡng đã chọn cho báo cáo: lỗi ≥ 5% khi có ít nhất 20 lượt gọi model; một lượt gọi chậm ≥ 8 giây; Từ chối ≥ 20% khi có ít nhất 10 phản hồi. Dưới số mẫu tối thiểu, màn hình báo ít dữ liệu. Không có phản hồi luôn được báo riêng.</p>
    </>}
  </div>;
}
