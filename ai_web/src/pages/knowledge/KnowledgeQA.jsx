// OKA-01: Hỏi đáp tri thức nghiệp vụ theo vai trò có trích dẫn hợp lệ + quản trị chỉ mục (ADM).
import { useEffect, useState } from 'react';
import { ai } from '../../api.js';
import Citations from '../../components/Citations.jsx';
import FallbackNotice from '../../components/FallbackNotice.jsx';
import ReviewPanel from '../../components/ReviewPanel.jsx';

const LABELS = {
  answer: 'Câu trả lời theo tài liệu nghiệp vụ',
  key_points: 'Điểm chính cần lưu ý',
};

export default function KnowledgeQA({ me }) {
  const [question, setQuestion] = useState('');
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);

  const isAdmin = me?.roles?.includes('ADM');
  const [indexInfo, setIndexInfo] = useState(null);
  const [newVer, setNewVer] = useState('');
  const [actReason, setActReason] = useState('');
  const [idxError, setIdxError] = useState(null);
  const [idxMsg, setIdxMsg] = useState('');
  const [idxBusy, setIdxBusy] = useState(false);

  const loadIndex = () => {
    if (isAdmin) ai.knowledgeIndex().then(setIndexInfo, setIdxError);
  };
  useEffect(() => { loadIndex(); }, [isAdmin]);

  const submit = async e => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    setData(null);
    try {
      setData(await ai.knowledgeQa({ question: question.trim() }));
    } catch (err) {
      setError(err);
    } finally {
      setBusy(false);
    }
  };

  const buildStaged = async e => {
    e.preventDefault();
    setIdxBusy(true);
    setIdxError(null);
    setIdxMsg('');
    try {
      await ai.knowledgeIndexBuild({ version: newVer.trim(), include_website: true });
      setIdxMsg(`Đã xây dựng bản chỉ mục chờ eval: ${newVer.trim()}.`);
      setNewVer('');
      loadIndex();
    } catch (err) {
      setIdxError(err);
    } finally {
      setIdxBusy(false);
    }
  };

  const evalActivate = async version => {
    setIdxBusy(true);
    setIdxError(null);
    setIdxMsg('');
    try {
      const res = await ai.knowledgeIndexActivate({
        version,
        reason: actReason.trim() || `Kích hoạt bản ${version} sau khi đạt eval`,
      });
      setIdxMsg(
        `Đã kích hoạt bản ${version} (Recall@5 = ${res.metrics.recall_at_5}, rò rỉ = ${res.metrics.unauthorized_leak_count}).`,
      );
      setActReason('');
      loadIndex();
    } catch (err) {
      setIdxError(err);
    } finally {
      setIdxBusy(false);
    }
  };

  const rollback = async version => {
    setIdxBusy(true);
    setIdxError(null);
    setIdxMsg('');
    try {
      await ai.activateComponentVersion(
        'ai2_knowledge_qa',
        'INDEX',
        version,
        actReason.trim() || `Rollback về bản chỉ mục ${version}`,
      );
      setIdxMsg(`Đã rollback chỉ mục về bản ${version}.`);
      setActReason('');
      loadIndex();
    } catch (err) {
      setIdxError(err);
    } finally {
      setIdxBusy(false);
    }
  };

  const out = data?.result?.output;

  return (
    <div>
      <h1>Hỏi đáp tri thức nghiệp vụ (OKA-01)</h1>
      <p className="muted">
        Trả lời dựa trên tài liệu <code>business_documents/</code> và nội dung website trong phạm vi vai trò của bạn.
        Không đủ nguồn sẽ trả &ldquo;chưa đủ căn cứ&rdquo;.
      </p>

      <form className="card" onSubmit={submit}>
        <label>
          Câu hỏi nghiệp vụ
          <textarea
            rows={3}
            placeholder="Ví dụ: Điều kiện hủy đơn dịch vụ theo BR-15 là gì? Hoặc: Khi sự cố hư hỏng hàng trên chuyến cần làm gì?"
            value={question}
            onChange={e => setQuestion(e.target.value)}
            minLength={2}
            maxLength={1500}
            required
          />
        </label>
        <div className="actions">
          <button className="btn primary" disabled={busy}>{busy ? 'Đang tra cứu…' : 'Hỏi trợ lý'}</button>
        </div>
      </form>

      <FallbackNotice error={error} />

      {data && out && (
        <>
          <div className="meta-row">
            <span className={`chip ${out.grounded ? 'chip-accepted' : 'chip-pending'}`}>
              {out.grounded ? 'Có căn cứ hợp lệ' : 'Chưa đủ căn cứ'}
            </span>
            <span className="muted small">Chỉ mục đang dùng: <span className="code">{data.index_version}</span></span>
            {out.injection_blocked && <span className="chip chip-rejected">Đã chặn chỉ thị bất hợp lệ</span>}
          </div>

          <ReviewPanel
            result={data.result}
            labels={LABELS}
            editable={['answer', 'key_points']}
            onUpdated={result => setData({ ...data, result })}
          />

          <section className="card">
            <Citations sources={data.citations} />
            {!data.citations?.length && <p className="muted small">Không có nguồn trích dẫn đủ điều kiện cho câu hỏi này.</p>}
            {data.citations?.length > 0 && (
              <div className="field">
                <div className="label">Đoạn trích đối chiếu</div>
                {data.citations.map((c, i) => (
                  <p key={i} className="small muted">
                    <strong>{c.doc_code} v{c.version} (Mục {c.section_id}):</strong> {c.excerpt}
                  </p>
                ))}
              </div>
            )}
          </section>
        </>
      )}

      {isAdmin && indexInfo && (
        <section className="card">
          <header className="card-head">
            <h3>Quản trị chỉ mục tri thức (ADM)</h3>
            <span className="chip chip-accepted">Đang chạy: {indexInfo.active_version}</span>
          </header>
          <p className="muted small">
            {indexInfo.document_count} tài liệu · {indexInfo.chunk_count} đoạn trích · Bản mới chỉ kích hoạt sau khi đạt bộ eval.
          </p>
          <form className="toolbar" onSubmit={buildStaged}>
            <input
              placeholder="Mã phiên bản mới, ví dụ v2"
              value={newVer}
              onChange={e => setNewVer(e.target.value)}
              pattern="[A-Za-z0-9._-]+"
              required
            />
            <button className="btn primary" disabled={idxBusy}>Xây dựng bản chờ eval</button>
            <input
              className="grow"
              placeholder="Lý do kích hoạt / rollback (tùy chọn)"
              value={actReason}
              onChange={e => setActReason(e.target.value)}
            />
          </form>
          {idxMsg && <div className="notice notice-warn">{idxMsg}</div>}
          <FallbackNotice error={idxError} />
          <table className="table">
            <thead>
              <tr><th>Phiên bản</th><th>Trạng thái</th><th>Số tài liệu / chunk</th><th>Báo cáo eval</th><th /></tr>
            </thead>
            <tbody>
              {indexInfo.versions.map(v => (
                <tr key={v.version}>
                  <td className="code">{v.version}</td>
                  <td><span className={`chip ${v.active ? 'chip-accepted' : 'chip-pending'}`}>{v.active ? 'Đang chạy' : 'Chờ / Cũ'}</span></td>
                  <td>{v.payload?.document_count ?? '-'} / {v.payload?.chunk_count ?? '-'}</td>
                  <td className="code small">{v.eval_report || 'Chưa chạy eval'}</td>
                  <td className="actions">
                    {!v.active && (
                      <>
                        <button className="btn primary small" disabled={idxBusy} onClick={() => evalActivate(v.version)}>
                          Chạy eval &amp; kích hoạt
                        </button>
                        {v.eval_report && (
                          <button className="btn ghost small" disabled={idxBusy} onClick={() => rollback(v.version)}>
                            Rollback
                          </button>
                        )}
                      </>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </section>
      )}
    </div>
  );
}
