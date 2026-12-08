// WAA-05: đối soát cuối ngày. Rule tạo ngoại lệ, AI chỉ tóm tắt; người phụ trách đóng từng mục.
import { useEffect, useMemo, useState } from 'react';
import { ai } from '../api.js';
import AgentProgress, { useAgentEvents } from '../components/AgentProgress.jsx';
import FallbackNotice from '../components/FallbackNotice.jsx';
import RuleCites from '../components/RuleCites.jsx';
import ScreenLink from '../components/ScreenLink.jsx';
import TraceViewer from '../components/TraceViewer.jsx';

const SOURCES = {
  transport: 'Vận tải', rental: 'Thuê xe', warehouse: 'Kho', approvals: 'Duyệt điều chỉnh kho',
  finance: 'Thu tiền và phụ phí', requests: 'Yêu cầu dịch vụ', ai: 'Job và đề xuất AI',
};
const SOURCE_STATUS = { OK: 'Đã quét', OUT_OF_SCOPE: 'Ngoài quyền', ERROR: 'Lỗi' };
const OWNERS = { DSP: 'Điều phối (DSP)', WHS: 'Kho (WHS)', FIN: 'Tài chính (FIN)', SAL: 'Kinh doanh (SAL)', MGR: 'Quản lý (MGR)' };
const STATUS = { OPEN: 'Đang mở', DONE: 'Đã xử lý', NOT_AN_ISSUE: 'Không phải lỗi', CLEARED: 'Đã hết trên hệ thống' };
const SEVERITY = { HIGH: 'Cao', MEDIUM: 'Trung bình', LOW: 'Thấp' };

function fmtTime(iso) {
  if (!iso) return '—';
  return new Date(iso).toLocaleString('vi-VN', { timeZone: 'Asia/Ho_Chi_Minh', hour12: false });
}

const DETAIL_LABELS = {
  committed_end: 'Hạn cam kết', status: 'Trạng thái', open_incidents: 'Sự cố mở', requested_start: 'Bắt đầu thuê',
  requested_end: 'Kết thúc thuê', expected_in_at: 'Dự kiến nhập', expected_out_at: 'Dự kiến xuất',
  draft_documents: 'Chứng từ nháp', item_codes: 'Mã hàng lệch', document_code: 'Chứng từ', order_code: 'Đơn',
  order_codes: 'Các đơn', reference: 'Số tham chiếu', method: 'Hình thức', payment_due_date: 'Hạn thanh toán',
  kind: 'Loại job', feature: 'Tính năng',
};
const ISO_TIME = /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}/;

function detailText(detail) {
  const show = v => (typeof v === 'string' && ISO_TIME.test(v) ? fmtTime(v) : v);
  const parts = Object.entries(detail || {}).map(([k, v]) =>
    `${DETAIL_LABELS[k] || k}: ${Array.isArray(v) ? v.map(show).join(', ') : show(v)}`);
  return parts.join(' · ');
}

function IssueRow({ issue, me, onChanged }) {
  const [note, setNote] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const canClose = issue.status === 'OPEN' && (me.roles.includes(issue.owner_role) || me.roles.includes('MGR'));

  const close = async status => {
    setBusy(true);
    setError(null);
    try {
      await ai.reconcileClose(issue.code, { status, note: note || undefined, version: issue.version });
      onChanged();
    } catch (err) {
      setError(err);
      if (err.code === 'VERSION_CONFLICT') onChanged();
    } finally {
      setBusy(false);
    }
  };

  return (
    <tr>
      <td>
        <span className={`chip chip-${issue.severity.toLowerCase()}`}>{SEVERITY[issue.severity]}</span>
        {issue.blocks_close && <div><span className="chip chip-block">Chặn đóng ngày</span></div>}
      </td>
      <td>
        <div><strong>{issue.title}</strong></div>
        <div className="code">{issue.ref_code}</div>
        {issue.detail && Object.keys(issue.detail).length > 0 && <div className="small muted">{detailText(issue.detail)}</div>}
        <RuleCites cites={issue.cites} />
      </td>
      <td><ScreenLink screen={issue.screen} /></td>
      <td>
        <span className={`chip chip-${issue.status.toLowerCase()}`}>{STATUS[issue.status]}</span>
        {issue.closed_by && <div className="small muted">{issue.closed_by} · {fmtTime(issue.closed_at)}</div>}
        {issue.close_note && <div className="small">{issue.close_note}</div>}
      </td>
      <td>
        {canClose ? (
          <div className="issue-actions">
            <input placeholder="Ghi chú xử lý" value={note} onChange={e => setNote(e.target.value)} maxLength={500} />
            <button className="btn primary small" disabled={busy} onClick={() => close('DONE')}>Đã xử lý</button>
            <button className="btn ghost small" disabled={busy || !note.trim()} title="Cần ghi lý do"
                    onClick={() => close('NOT_AN_ISSUE')}>Không phải lỗi</button>
            <FallbackNotice error={error} />
          </div>
        ) : <span className="muted small">—</span>}
      </td>
    </tr>
  );
}

export default function DailyReconcile({ me }) {
  const [issues, setIssues] = useState(null);
  const [run, setRun] = useState(null);
  const [filter, setFilter] = useState('OPEN');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const [showTrace, setShowTrace] = useState(false);
  const progress = useAgentEvents();

  const load = async () => {
    try {
      const [list, runs] = await Promise.all([ai.reconcileIssues(), ai.reconcileRuns()]);
      setIssues(list);
      setRun(runs.items[0] || null);
    } catch (err) {
      setError(err);
    }
  };
  useEffect(() => { load(); }, []);

  const runNow = async () => {
    setBusy(true);
    setError(null);
    progress.reset();
    try {
      const out = await ai.reconcileRunStream(progress.onEvent);
      setRun(out.run);
      setIssues(out.issues);
    } catch (err) {
      setError(err);
    } finally {
      setBusy(false);
    }
  };

  const grouped = useMemo(() => {
    const items = (issues?.items || []).filter(i => !filter || i.status === filter);
    const out = {};
    for (const i of items) (out[i.owner_role] ||= []).push(i);
    return out;
  }, [issues, filter]);

  const summary = issues?.summary;
  const today = new Date().toLocaleDateString('vi-VN', { timeZone: 'Asia/Ho_Chi_Minh' });

  return (
    <div>
      <div>
        <h1>Đối soát cuối ngày</h1>
        <p className="subtitle">Ngày {today}. Số liệu do rule tính trên dữ liệu bạn có quyền xem; AI chỉ tóm tắt. Không có thao tác nào sửa dữ liệu nghiệp vụ.</p>
      </div>
      <div className="toolbar">
        <button className="btn primary" onClick={runNow} disabled={busy}>{busy ? 'Đang đối soát…' : 'Chạy đối soát'}</button>
        <label className="toolbar">
          <span className="small muted">Hiển thị</span>
          <select value={filter} onChange={e => setFilter(e.target.value)}>
            <option value="OPEN">Đang mở</option>
            <option value="">Tất cả</option>
            <option value="DONE">Đã xử lý</option>
            <option value="NOT_AN_ISSUE">Không phải lỗi</option>
            <option value="CLEARED">Đã hết trên hệ thống</option>
          </select>
        </label>
      </div>
      <AgentProgress events={progress.events} running={busy} />
      <FallbackNotice error={error} />

      {summary && (
        <div className={`banner banner-${summary.day_can_close ? 'closed' : 'open'}`}>
          <strong>{summary.day_can_close ? 'Không còn mục chặn đóng ngày' : `Còn ${summary.open_blocking} mục chặn đóng ngày`}</strong>
          <span>{summary.open} mục đang mở / {summary.total} mục hôm nay</span>
        </div>
      )}

      {run && (
        <section className="card">
          <header className="card-head">
            <h3>Lần chạy <span className="code">{run.code}</span></h3>
            <span className={`chip chip-${run.status.toLowerCase()}`}>{run.status === 'COMPLETE' ? 'Đủ nguồn' : 'Thiếu nguồn'}</span>
          </header>
          <p className="small muted">
            {fmtTime(run.created_at)} · {run.username} ({run.roles.join(', ')}) · rule {run.rule_version}
          </p>
          <div>
            <div className="label">Tóm tắt {run.summary.mode === 'AI' ? '(AI)' : '(dựng bằng rule)'}</div>
            <p>{run.summary.summary}</p>
            {run.summary.groups?.length > 0 && (
              <ul className="list">
                {run.summary.groups.map((g, i) => (
                  <li key={i}><strong>{g.title}</strong>: {g.note} <span className="code muted">{g.rule_codes.join(', ')}</span></li>
                ))}
              </ul>
            )}
          </div>
          <div className="table-wrap">
            <table className="table">
              <thead><tr><th>Nguồn</th><th>Trạng thái</th><th>Số hồ sơ</th><th>Thời điểm đọc</th><th>Ghi chú</th></tr></thead>
              <tbody>
                {Object.entries(run.sources).map(([key, s]) => (
                  <tr key={key}>
                    <td>{SOURCES[key] || key}</td>
                    <td><span className={`chip chip-${s.status.toLowerCase()}`}>{SOURCE_STATUS[s.status] || s.status}</span></td>
                    <td>{s.checked ?? 0}</td>
                    <td>{fmtTime(s.fetched_at)}</td>
                    <td className="small">{s.truncated ? 'Danh sách bị cắt, chưa đọc hết. ' : ''}{s.message || ''}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {run.trace_code && (
            <button className="btn ghost small" onClick={() => setShowTrace(!showTrace)}>
              {showTrace ? 'Ẩn trace' : 'Xem trace'}
            </button>
          )}
          {showTrace && <TraceViewer code={run.trace_code} />}
        </section>
      )}

      {issues && Object.keys(grouped).length === 0 && (
        <p className="muted">{run ? 'Không có ngoại lệ nào ở bộ lọc này.' : 'Hôm nay chưa chạy đối soát.'}</p>
      )}
      {Object.entries(grouped).map(([owner, items]) => (
        <section className="card" key={owner}>
          <div className="owner-head"><h3>{OWNERS[owner] || owner}</h3><span className="chip">{items.length}</span></div>
          <div className="table-wrap">
            <table className="table">
              <thead><tr><th>Mức</th><th>Ngoại lệ</th><th>Xử lý tại</th><th>Trạng thái</th><th>Đóng mục</th></tr></thead>
              <tbody>
                {items.map(i => <IssueRow key={i.code} issue={i} me={me} onChanged={load} />)}
              </tbody>
            </table>
          </div>
        </section>
      ))}
    </div>
  );
}
