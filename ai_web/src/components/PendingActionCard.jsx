// Đề xuất ghi vào hệ thống nghiệp vụ. Chỉ ghi khi người được giao bấm Xác nhận.
import { useState } from 'react';
import { ai } from '../api.js';
import DiffView from './DiffView.jsx';
import FallbackNotice from './FallbackNotice.jsx';

const STATUS = {
  PENDING: 'Chờ xác nhận', EXECUTING: 'Đang ghi', EXECUTED: 'Đã ghi', FAILED: 'Ghi thất bại',
  OUTCOME_UNKNOWN: 'Chưa rõ kết quả', REJECTED: 'Đã từ chối', EXPIRED: 'Hết hạn',
};

const HINT = {
  VERSION_CONFLICT: 'Hồ sơ đã được người khác sửa sau khi AI đọc. Chạy lại AI để có đề xuất mới.',
  OUTCOME_UNKNOWN: 'Kiểm tra hồ sơ trên cổng nội bộ trước khi làm lại, tránh ghi hai lần.',
};

export default function PendingActionCard({ action: initial, beforeText, afterText }) {
  const [action, setAction] = useState(initial);
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);
  const open = action.status === 'PENDING' || action.status === 'FAILED';

  const run = async fn => {
    setBusy(true);
    setError(null);
    try {
      setAction(await fn(action.code));
    } catch (e) {
      setError(e);
      try { setAction(await ai.action(action.code)); } catch { /* giữ trạng thái cũ */ }
    } finally {
      setBusy(false);
    }
  };

  return (
    <section className="card">
      <header className="card-head">
        <h3>Đề xuất ghi vào hệ thống <span className="code">{action.code}</span></h3>
        <span className={`chip chip-${action.status.toLowerCase()}`}>{STATUS[action.status]}</span>
      </header>
      <p>{action.summary} · <span className="code">{action.method} {action.path}</span></p>
      <DiffView before={beforeText ?? action.before} after={afterText ?? action.after}
                beforeTitle="Hiện tại" afterTitle="Sau khi xác nhận" />
      <p className="muted small">Hết hạn lúc {new Date(action.expires_at).toLocaleString('vi-VN')}.
        Hệ thống nghiệp vụ sẽ kiểm lại quyền và trạng thái khi ghi.</p>
      <FallbackNotice error={error} />
      {error && HINT[error.code] && <p className="hint">{HINT[error.code]}</p>}
      {open && (
        <div className="actions">
          <span className="grow" />
          {action.status === 'PENDING' && (
            <button className="btn ghost" disabled={busy} onClick={() => run(ai.reject)}>Từ chối</button>
          )}
          <button className="btn primary" disabled={busy} onClick={() => run(ai.confirm)}>
            {action.status === 'FAILED' ? 'Thử ghi lại' : 'Xác nhận ghi'}
          </button>
        </div>
      )}
    </section>
  );
}
