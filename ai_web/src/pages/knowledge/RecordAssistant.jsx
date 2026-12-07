import { linkedRecord } from '../../workspace/recordContext';
// OKA-04: Trợ lý theo ngữ cảnh hồ sơ (REQ/ORD/TRP/RNT/LOT) — checklist bước hợp lệ + phát hiện lệch version.
import { useState } from 'react';
import { ai } from '../../api.js';
import Citations from '../../components/Citations.jsx';
import FallbackNotice from '../../components/FallbackNotice.jsx';
import ReviewPanel from '../../components/ReviewPanel.jsx';

const LABELS = {
  guidance_summary: 'Tóm tắt ngữ cảnh & hướng dẫn',
  operational_notes: 'Lưu ý vận hành',
};

export default function RecordAssistant() {
  const [recordCode, setRecordCode] = useState(() => linkedRecord('(ORD|REQ|TRP|RNT|LOT)'));
  const [expectedVersion, setExpectedVersion] = useState('');
  const [question, setQuestion] = useState('');
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);

  const runFetch = async (overrideVersion) => {
    setBusy(true);
    setError(null);
    try {
      const payload = {
        record_code: recordCode.trim().toUpperCase(),
        question: question.trim() || undefined,
      };
      const verToSend = overrideVersion !== undefined ? overrideVersion : expectedVersion.trim();
      if (verToSend) payload.expected_version = Number(verToSend);
      const res = await ai.knowledgeContext(payload);
      setData(res);
      if (res.record?.version != null) {
        setExpectedVersion(String(res.record.version));
      }
    } catch (err) {
      setError(err);
    } finally {
      setBusy(false);
    }
  };

  const onSubmit = e => {
    e.preventDefault();
    runFetch();
  };

  const isStale = error?.code === 'STALE_RECORD_VERSION';

  return (
    <div>
      <h1>Trợ lý theo hồ sơ</h1>
      <p className="muted">
        Đọc trạng thái và phiên bản trực tiếp từ phần mềm lõi bằng quyền tài khoản của bạn, tính checklist bước hợp lệ
        bằng quy tắc hệ thống và gắn trích dẫn SOP/POL tương ứng.
      </p>

      <form className="card" onSubmit={onSubmit}>
        <div className="toolbar">
          <input
            placeholder="Mã hồ sơ (REQ-/ORD-/TRP-/RNT-/LOT-)"
            value={recordCode}
            onChange={e => setRecordCode(e.target.value)}
            pattern="[A-Za-z]{3}-\d{4,12}"
            required
          />
          <input
            type="number"
            min="1"
            placeholder="Version đang xem (tùy chọn)"
            value={expectedVersion}
            onChange={e => setExpectedVersion(e.target.value)}
            style={{ width: 220 }}
          />
          <button className="btn primary" disabled={busy}>{busy ? 'Đang kiểm tra…' : 'Xem hướng dẫn'}</button>
        </div>
        <input
          placeholder="Câu hỏi bổ sung về hồ sơ này (không bắt buộc)"
          value={question}
          onChange={e => setQuestion(e.target.value)}
          maxLength={1000}
        />
      </form>

      {isStale ? (
        <div className="notice notice-warn" role="alert">
          <strong>{error.message}</strong>
          <p>
            Phiên bản bạn đang mở: <code>v{error.details?.expected_version}</code> · Phiên bản mới nhất trên hệ thống lõi:{' '}
            <code>v{error.details?.current_version}</code>.
          </p>
          <div className="actions">
            <button className="btn primary small" disabled={busy} onClick={() => runFetch('')}>
              Tải lại phiên bản mới nhất
            </button>
          </div>
        </div>
      ) : (
        <FallbackNotice error={error} />
      )}

      {data && (
        <>
          <section className="card">
            <div className="meta-row">
              <strong>{data.record.code}</strong>
              <span className="chip chip-accepted">{data.record.type}</span>
              <span className="chip chip-pending">Trạng thái: {data.record.status}</span>
              {data.record.version != null && (
                <span className="muted small code">Phiên bản: v{data.record.version}</span>
              )}
              <button className="btn ghost small" disabled={busy} onClick={() => runFetch(String(data.record.version || ''))}>
                Kiểm tra version &amp; làm mới
              </button>
            </div>

            {data.blocking_warnings?.length > 0 && (
              <div className="notice notice-warn">
                <strong>Cảnh báo / Điều kiện cần lưu ý</strong>
                <ul>
                  {data.blocking_warnings.map((w, i) => <li key={i}>{w}</li>)}
                </ul>
              </div>
            )}

            <div className="field">
              <div className="label">Bước bạn thực hiện được (tính theo quy tắc Stage 1)</div>
              {data.checklist.length === 0 ? <p className="muted">Vai trò của bạn không có bước nào ở trạng thái này.</p> : (
                <ul className="checklist">
                  {data.checklist.map((item, i) => (
                    <li key={i} className={item.blocking ? 'blocking' : ''}>
                      <div className="meta-row">
                        <strong>{item.step}</strong>
                        <span className="chip">{item.allowed_roles.join(', ')}</span>
                        {item.blocking && <span className="chip chip-rejected">Ưu tiên / Chặn bước sau</span>}
                      </div>
                      <div className="small muted">{item.detail} · <span className="code">{item.rule_ref}</span></div>
                    </li>
                  ))}
                </ul>
              )}
            </div>
            {data.other_role_steps?.length > 0 && (
              <div className="field">
                <div className="label">Cần người khác thực hiện</div>
                <ul className="list">
                  {data.other_role_steps.map((item, i) => (
                    <li key={i}>{item.step} <span className="chip chip-pending">{item.allowed_roles.join(', ')}</span>
                      {item.blocking && <span className="chip chip-rejected">Chặn bước sau</span>}
                      <span className="small muted"> · <span className="code">{item.rule_ref}</span></span>
                    </li>
                  ))}
                </ul>
              </div>
            )}
            <Citations sources={data.citations} />
          </section>

          <ReviewPanel
            result={data.result}
            labels={LABELS}
            editable={['guidance_summary', 'operational_notes']}
            onUpdated={result => setData({ ...data, result })}
          />
        </>
      )}
    </div>
  );
}
