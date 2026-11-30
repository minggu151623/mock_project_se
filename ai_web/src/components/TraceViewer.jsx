// Xem trace của Agent/pipeline: bước, tool, kết quả rút gọn, nguồn, lỗi. Không hiện chain-of-thought.
import { useEffect, useState } from 'react';
import { ai } from '../api.js';
import FallbackNotice from './FallbackNotice.jsx';

export default function TraceViewer({ code }) {
  const [trace, setTrace] = useState(null);
  const [error, setError] = useState(null);

  useEffect(() => {
    if (!code) return;
    ai.trace(code).then(setTrace, setError);
  }, [code]);

  if (error) return <FallbackNotice error={error} />;
  if (!trace) return <p className="muted">Đang tải trace…</p>;
  return (
    <section className="card">
      <header className="card-head">
        <h3>Trace <span className="code">{trace.code}</span></h3>
        <span className="chip">{trace.status}</span>
      </header>
      {trace.stop_reason && <p>{trace.stop_reason}</p>}
      <table className="table">
        <thead><tr><th>#</th><th>Tool</th><th>Kết quả</th><th>Lần</th><th>ms</th><th>Tóm tắt</th></tr></thead>
        <tbody>
          {trace.steps.map(s => (
            <tr key={s.seq}>
              <td>{s.seq}</td>
              <td className="code">{s.tool}</td>
              <td><span className={`chip chip-${s.outcome.toLowerCase()}`}>{s.outcome}</span></td>
              <td>{s.attempt}</td>
              <td>{s.duration_ms}</td>
              <td className="summary">{s.result_summary}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </section>
  );
}
