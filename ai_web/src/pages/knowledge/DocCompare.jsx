// OKA-03: So sánh hai phiên bản tài liệu nghiệp vụ và phân tích tác động theo vai trò.
import { useEffect, useState } from 'react';
import { ai } from '../../api.js';
import Citations from '../../components/Citations.jsx';
import DiffView from '../../components/DiffView.jsx';
import FallbackNotice from '../../components/FallbackNotice.jsx';
import ReviewPanel from '../../components/ReviewPanel.jsx';

const LABELS = {
  impact_summary: 'Tóm tắt ảnh hưởng thay đổi',
  impacted_roles: 'Vai trò bị ảnh hưởng',
  action_items: 'Khuyến nghị áp dụng',
};

export default function DocCompare() {
  const [docs, setDocs] = useState([]);
  const [docCode, setDocCode] = useState('');
  const [fromVer, setFromVer] = useState('');
  const [toVer, setToVer] = useState('');
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    ai.knowledgeDocuments(true).then(res => {
      const multi = (res.items || []).filter(d => d.versions.length >= 2);
      setDocs(multi);
      if (multi.length) {
        setDocCode(multi[0].code);
        setFromVer(multi[0].versions[0].version);
        setToVer(multi[0].versions[multi[0].versions.length - 1].version);
      }
    }, setError);
  }, []);

  const selectedDoc = docs.find(d => d.code === docCode);

  const onSelectDoc = code => {
    setDocCode(code);
    const found = docs.find(d => d.code === code);
    if (found && found.versions.length >= 2) {
      setFromVer(found.versions[0].version);
      setToVer(found.versions[found.versions.length - 1].version);
    }
  };

  const submit = async e => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    setData(null);
    try {
      setData(await ai.knowledgeCompare({ doc_code: docCode, from_version: fromVer, to_version: toVer }));
    } catch (err) {
      setError(err);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div>
      <h1>So sánh phiên bản tài liệu (OKA-03)</h1>
      <p className="muted">
        Chỉ hiển thị các tài liệu có từ hai phiên bản trở lên nằm trong phạm vi quyền đọc của vai trò bạn.
      </p>

      <form className="card" onSubmit={submit}>
        {docs.length === 0 ? (
          <p className="muted">Hiện chưa có tài liệu nào có từ 2 phiên bản trở lên trong quyền đọc của bạn.</p>
        ) : (
          <div className="toolbar">
            <select value={docCode} onChange={e => onSelectDoc(e.target.value)}>
              {docs.map(d => (
                <option key={d.code} value={d.code}>{d.code} – {d.title}</option>
              ))}
            </select>
            <select value={fromVer} onChange={e => setFromVer(e.target.value)}>
              {(selectedDoc?.versions || []).map(v => (
                <option key={v.version} value={v.version}>Bản gốc: v{v.version} ({v.status})</option>
              ))}
            </select>
            <select value={toVer} onChange={e => setToVer(e.target.value)}>
              {(selectedDoc?.versions || []).map(v => (
                <option key={v.version} value={v.version}>Bản mới: v{v.version} ({v.status})</option>
              ))}
            </select>
            <button className="btn primary" disabled={busy || fromVer === toVer}>
              {busy ? 'Đang so sánh…' : 'So sánh phiên bản'}
            </button>
          </div>
        )}
      </form>

      <FallbackNotice error={error} />

      {data && (
        <>
          <ReviewPanel
            result={data.result}
            labels={LABELS}
            editable={['impact_summary', 'action_items']}
            onUpdated={result => setData({ ...data, result })}
          />
          <section className="card">
            <h3>Khác biệt nội dung song song</h3>
            <DiffView
              before={data.before_text}
              after={data.after_text}
              beforeTitle={data.before_title}
              afterTitle={data.after_title}
            />
            <Citations sources={data.citations} />
          </section>
        </>
      )}
    </div>
  );
}
