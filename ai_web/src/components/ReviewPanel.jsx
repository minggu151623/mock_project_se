// Khung duyệt kết quả AI: Chấp nhận / Sửa / Từ chối (AI-NFR-04). Feedback gắn với phiên bản kết quả.
import { useState } from 'react';
import { ai } from '../api.js';
import FallbackNotice from './FallbackNotice.jsx';

function toText(value) {
  return Array.isArray(value) ? value.join('\n') : String(value ?? '');
}

function fromText(original, text) {
  return Array.isArray(original) ? text.split('\n').map(s => s.trim()).filter(Boolean) : text;
}

export default function ReviewPanel({ result, labels = {}, editable, onUpdated, onEdit }) {
  const fields = editable || Object.keys(result.output).filter(k => typeof result.output[k] === 'string'
    || Array.isArray(result.output[k]));
  const [mode, setMode] = useState('view');
  const [draft, setDraft] = useState({});
  const [comment, setComment] = useState('');
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);
  const decided = result.status !== 'PROPOSED';

  const startEdit = () => {
    setDraft(Object.fromEntries(fields.map(f => [f, toText(result.output[f])])));
    setMode('edit');
  };

  const send = async decision => {
    setBusy(true);
    setError(null);
    try {
      const corrected = decision === 'EDIT'
        ? Object.fromEntries(fields.map(f => [f, fromText(result.output[f], draft[f])]))
        : undefined;
      if (decision === 'EDIT' && onEdit) {
        await onEdit(corrected);
        setMode('view');
        return;
      }
      const updated = await ai.feedback(result.code, {
        decision, result_version: result.result_version, corrected, comment: comment || undefined,
      });
      setMode('view');
      onUpdated?.(updated);
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  };

  return (
    <section className="card">
      <header className="card-head">
        <h3>Kết quả AI <span className="code">{result.code}</span></h3>
        <span className={`chip chip-${result.status.toLowerCase()}`}>{STATUS[result.status]}</span>
      </header>
      <p className="muted small">
        Đây là đề xuất, chưa phải dữ liệu chính thức. Model {result.versions.model} · prompt {result.versions.prompt}
      </p>

      {fields.map(f => (
        <div className="field" key={f}>
          <div className="label">{labels[f] || f}</div>
          {mode === 'edit' ? (
            <textarea rows={Array.isArray(result.output[f]) ? 4 : 3} value={draft[f]}
                      onChange={e => setDraft({ ...draft, [f]: e.target.value })} />
          ) : Array.isArray(result.output[f]) ? (
            result.output[f].length ? <ul>{result.output[f].map((x, i) => <li key={i}>{x}</li>)}</ul>
              : <p className="muted">Không có</p>
          ) : (
            <p className="pre">{result.output[f]}</p>
          )}
        </div>
      ))}

      <FallbackNotice error={error} />
      {!decided && (
        <div className="actions">
          <input className="grow" placeholder="Ghi chú cho đội AI (không bắt buộc)" value={comment}
                 onChange={e => setComment(e.target.value)} maxLength={1000} />
          {mode === 'edit' ? (
            <>
              <button className="btn ghost" disabled={busy} onClick={() => setMode('view')}>Hủy</button>
              <button className="btn primary" disabled={busy} onClick={() => send('EDIT')}>Lưu bản đã sửa</button>
            </>
          ) : (
            <>
              <button className="btn danger" disabled={busy} onClick={() => send('REJECT')}>Từ chối</button>
              <button className="btn ghost" disabled={busy} onClick={startEdit}>Sửa</button>
              <button className="btn primary" disabled={busy} onClick={() => send('ACCEPT')}>Chấp nhận</button>
            </>
          )}
        </div>
      )}
    </section>
  );
}

const STATUS = { PROPOSED: 'Chờ duyệt', ACCEPTED: 'Đã chấp nhận', EDITED: 'Đã sửa', REJECTED: 'Đã từ chối' };
