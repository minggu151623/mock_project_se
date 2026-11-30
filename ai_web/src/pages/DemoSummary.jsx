// Trang mẫu của nền tảng: nhập mã yêu cầu → AI tóm tắt → duyệt → xác nhận ghi phần làm rõ.
// Các phần AI2→AI5 làm trang của mình theo cùng khuôn này.
import { useState } from 'react';
import { ai } from '../api.js';
import FallbackNotice from '../components/FallbackNotice.jsx';
import PendingActionCard from '../components/PendingActionCard.jsx';
import ReviewPanel from '../components/ReviewPanel.jsx';

const LABELS = {
  summary: 'Tóm tắt',
  unclear_points: 'Điểm chưa rõ',
  clarification_questions: 'Câu hỏi làm rõ',
  missing_fields: 'Trường bắt buộc còn thiếu (hệ thống tính)',
};

export default function DemoSummary() {
  const [code, setCode] = useState('');
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);

  const run = async e => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    setData(null);
    try {
      setData(await ai.demoSummary(code.trim().toUpperCase()));
    } catch (err) {
      setError(err);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div>
      <h1>Tóm tắt yêu cầu dịch vụ</h1>
      <form className="toolbar" onSubmit={run}>
        <input placeholder="Mã yêu cầu, ví dụ REQ-000001" value={code} onChange={e => setCode(e.target.value)}
               pattern="[Rr][Ee][Qq]-\d{6}" required />
        <button className="btn primary" disabled={busy}>{busy ? 'Đang xử lý…' : 'Chạy AI'}</button>
      </form>
      <FallbackNotice error={error} />
      {data && (
        <>
          <p className="muted">Đọc hồ sơ {data.request.code} ở phiên bản {data.request.version}, trạng thái {data.request.status}.</p>
          <p>
            {LABELS.missing_fields}:{' '}
            {data.result.output.missing_fields.length
              ? <span className="code">{data.result.output.missing_fields.join(', ')}</span>
              : 'không có'}
          </p>
          <ReviewPanel result={data.result} labels={LABELS}
                       editable={['summary', 'unclear_points', 'clarification_questions']}
                       onUpdated={result => setData({ ...data, result })} />
          {data.pending_action && (
            <PendingActionCard action={data.pending_action}
                               beforeText={`Trạng thái: ${data.pending_action.before.status}`}
                               afterText={`Trạng thái: ${data.pending_action.after.status}\n\n${data.pending_action.after.clarification}`} />
          )}
        </>
      )}
    </div>
  );
}
