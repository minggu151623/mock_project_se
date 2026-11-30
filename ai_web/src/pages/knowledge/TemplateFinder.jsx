// OKA-02: Tìm biểu mẫu (TPL-*) theo tình huống nghiệp vụ — chỉ đề xuất phiên bản ACTIVE.
import { useState } from 'react';
import { ai } from '../../api.js';
import Citations from '../../components/Citations.jsx';
import FallbackNotice from '../../components/FallbackNotice.jsx';
import ReviewPanel from '../../components/ReviewPanel.jsx';

const LABELS = {
  summary: 'Đề xuất biểu mẫu',
};

export default function TemplateFinder() {
  const [situation, setSituation] = useState('');
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);

  const submit = async e => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    setData(null);
    try {
      setData(await ai.knowledgeTemplates({ situation: situation.trim() }));
    } catch (err) {
      setError(err);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div>
      <h1>Tìm biểu mẫu theo tình huống (OKA-02)</h1>
      <p className="muted">
        Hệ thống chỉ gợi ý biểu mẫu đang có hiệu lực (<strong>ACTIVE</strong>) trong phạm vi vai trò của bạn;
        không bao giờ đề xuất bản <code>SUPERSEDED</code> hay <code>DRAFT</code>.
      </p>

      <form className="card" onSubmit={submit}>
        <label>
          Mô tả tình huống nghiệp vụ
          <textarea
            rows={3}
            placeholder="Ví dụ: Xe vận tải bị hư hỏng hàng hóa trên đường cần lập biên bản báo cáo MGR..."
            value={situation}
            onChange={e => setSituation(e.target.value)}
            minLength={2}
            maxLength={1500}
            required
          />
        </label>
        <div className="actions">
          <button className="btn primary" disabled={busy}>{busy ? 'Đang tìm…' : 'Tìm biểu mẫu ACTIVE'}</button>
        </div>
      </form>

      <FallbackNotice error={error} />

      {data && (
        <>
          <ReviewPanel
            result={data.result}
            labels={LABELS}
            editable={['summary']}
            onUpdated={result => setData({ ...data, result })}
          />

          {data.recommendations?.length > 0 && (
            <section className="card">
              <h3>Danh sách biểu mẫu ACTIVE phù hợp</h3>
              <table className="table">
                <thead>
                  <tr><th>Mã &amp; Phiên bản</th><th>Tên biểu mẫu</th><th>Lý do áp dụng</th><th>Hiệu lực từ</th></tr>
                </thead>
                <tbody>
                  {data.recommendations.map(r => (
                    <tr key={`${r.doc_code}-${r.version}`}>
                      <td>
                        <div className="code"><strong>{r.doc_code}</strong> v{r.version}</div>
                        <span className="chip chip-accepted">{r.status}</span>
                      </td>
                      <td>{r.title}</td>
                      <td>{r.why_applicable}</td>
                      <td className="code small">{r.effective_date}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
              <Citations sources={data.citations} />
            </section>
          )}
        </>
      )}
    </div>
  );
}
