import { useEffect, useState } from 'react';
import { ai } from '../../api.js';

const today = () => {
  const now = new Date();
  return new Date(now.getTime() - now.getTimezoneOffset() * 60000).toISOString().slice(0, 10);
};

const PRIORITIES = [
  ['CRITICAL', 'Critical'],
  ['HIGH', 'Cần xử lý'],
];

const formatNumber = value => Number(value || 0).toLocaleString('vi-VN');
const formatTime = value => value ? new Date(value).toLocaleString('vi-VN', { timeZone: 'Asia/Ho_Chi_Minh' }) : '—';
const SOURCES = [['TRIP', 'Chuyến'], ['RENTAL', 'Thuê xe'], ['ORDER', 'Đơn'],
  ['WAREHOUSE', 'Kho'], ['SCHEDULE', 'Lịch xe'], ['RECEIVABLE', 'Công nợ'],
  ['INCIDENT', 'Sự cố chưa đóng'], ['EVIDENCE', 'Thiếu bằng chứng giao hàng'],
  ['WAREHOUSE_DOC', 'Chứng từ kho nháp'], ['RISK_TRIP', 'Chuyến chưa phân công gần hạn'],
  ['RISK_RENTAL', 'Thuê xe chưa giữ gần giờ bắt đầu']];

export default function MorningBulletin() {
  const [day, setDay] = useState(today);
  const [data, setData] = useState(null);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const [assignmentDrafts, setAssignmentDrafts] = useState({});
  const [sources, setSources] = useState(SOURCES.map(([code]) => code));
  const [minPriority, setMinPriority] = useState('HIGH');

  const load = async selectedDay => {
    setBusy(true);
    setError('');
    try {
      const response = await ai.morningBulletin(selectedDay);
      setData(response);
      setAssignmentDrafts({});
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  };

  useEffect(() => { load(day); }, []);

  const generate = async () => {
    setBusy(true);
    setError('');
    try {
      const response = await ai.generateMorningBulletin({ source_types: sources, min_priority: minPriority });
      setData(response);
      setDay(response.bulletin.date);
      setAssignmentDrafts({});
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  };

  const updateItem = async (item, body) => {
    setBusy(true);
    setError('');
    try {
      const response = await ai.updateBulletinItem(data.bulletin.date, item.item_code, body);
      setData(current => ({ ...current, bulletin: response.bulletin }));
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  };

  const bulletin = data?.bulletin;
  const scheduler = data?.scheduler;
  return (
    <div>
      <h1>Bản tin vận hành đầu ngày</h1>
      <p className="muted">
        Bản tin được tổng hợp theo quy tắc, không dùng AI để suy đoán số liệu. Đánh dấu và giao việc chỉ lưu trong hệ thống AI.
      </p>

      <section className="card">
        <div className="toolbar">
          <label>Ngày bản tin
            <input type="date" value={day} onChange={event => setDay(event.target.value)} />
          </label>
          <button className="btn ghost" disabled={busy || !day} onClick={() => load(day)}>Tải bản tin</button>
          <button className="btn primary" disabled={busy} onClick={generate}>
            {busy ? 'Đang xử lý…' : 'Tổng hợp / cập nhật hôm nay'}
          </button>
        </div>
        <fieldset><legend>Loại nguồn</legend>
          {SOURCES.map(([code, label]) => <label key={code} style={{ marginRight: '1rem' }}>
            <input type="checkbox" checked={sources.includes(code)} onChange={event =>
              setSources(current => event.target.checked ? [...current, code] : current.filter(value => value !== code))} /> {label}
          </label>)}
        </fieldset>
        <label>Mức ưu tiên tối thiểu <select value={minPriority} onChange={event => setMinPriority(event.target.value)}>
          <option value="HIGH">Cần xử lý</option><option value="CRITICAL">Critical</option>
        </select></label>
        {scheduler?.enabled
          ? <p className="muted small">Tự động chạy hằng ngày lúc {scheduler.run_at} ({scheduler.timezone}).</p>
          : <p className="hint">Tác vụ tự động chưa bật: cần cấu hình tài khoản dịch vụ AI_SVC_USERNAME/AI_SVC_PASSWORD. Có thể tổng hợp bằng nút phía trên.</p>}
        {scheduler?.last_job && <p className="muted small">
          Job gần nhất: {scheduler.last_job.status} · {scheduler.last_job.updated_at}
          {scheduler.last_job.error ? ` · ${scheduler.last_job.error}` : ''}
        </p>}
        {error && <p role="alert" className="notice notice-error">{error}</p>}
      </section>

      {!bulletin && !busy && <section className="card">
        Chưa có bản tin cho ngày {day}. Chọn “Tổng hợp / cập nhật hôm nay” để lấy dữ liệu hiện tại.
      </section>}

      {bulletin && <>
        <section className="grid">
          <article className="card">
            <span className="muted small">Chuyến vận tải quá hạn · Critical</span>
            <strong>{bulletin.dashboard_counts.trips_overdue == null ? '—' : formatNumber(bulletin.dashboard_counts.trips_overdue)}</strong>
          </article>
          <article className="card">
            <span className="muted small">Xe thuê quá hạn · Critical</span>
            <strong>{bulletin.dashboard_counts.rentals_overdue == null ? '—' : formatNumber(bulletin.dashboard_counts.rentals_overdue)}</strong>
          </article>
          <article className="card">
            <span className="muted small">Đơn đã xác nhận · Cần xử lý</span>
            <strong>{bulletin.dashboard_counts.orders_confirmed == null ? '—' : formatNumber(bulletin.dashboard_counts.orders_confirmed)}</strong>
          </article>
          <article className="card">
            <span className="muted small">Lô kho chờ nhập · Cần xử lý</span>
            <strong>{bulletin.source_counts.warehouse == null ? '—' : formatNumber(bulletin.source_counts.warehouse)}</strong>
          </article>
        </section>

        <p className="muted small">
          Tạo lúc {formatTime(bulletin.generated_at)} · Dữ liệu Core tại {formatTime(bulletin.data_as_of)}.
        </p>
        {bulletin.quality?.missing_sources?.length > 0 && <p role="alert" className="notice notice-error">
          Nguồn thiếu: {bulletin.quality.missing_sources.join(', ')}. Các mục còn lại vẫn hiển thị; nguồn lỗi có thể chứa mục critical chưa được kiểm chứng.
        </p>}
        {bulletin.quality?.sources && <p className="muted small">Nguồn: {Object.entries(bulletin.quality.sources).map(([name, state]) =>
          `${name} ${state.status}${state.updated_at ? ` (${formatTime(state.updated_at)})` : ''}`).join(' · ')}</p>}
        {!bulletin.quality.critical_complete && <p role="alert" className="notice notice-error">
          Không thể xác nhận đủ mục critical từ Core API; cần kiểm tra báo cáo đối chiếu.
        </p>}

        {bulletin.groups.length === 0
          ? <section className="card">Không có mục cần chú ý trong bản tin này.</section>
          : bulletin.groups.map(group => (
            <section className="card" key={group.owner_key}>
              <h2>{group.owner}</h2>
              {PRIORITIES.map(([priority, label]) => {
                const items = group.priorities[priority] || [];
                if (!items.length) return null;
                return (
                  <div key={priority}>
                    <h3>{label} · {items.length}</h3>
                    <div className="grid">
                      {items.map(item => (
                        <article className="card" key={item.item_code}>
                          <div className="card-head">
                            <strong>{item.title}</strong>
                            <span className={`chip ${priority === 'CRITICAL' ? 'chip-failed' : 'chip-pending'}`}>
                              {priority}
                            </span>
                          </div>
                          <p>{item.summary}</p>
                          <p className="muted small">
                            {item.source_type} · {item.status} · Hạn: {formatTime(item.due_at)}
                          </p>
                          {item.details?.rule_code && <p className="muted small">Rule: {item.details.rule_code} · {item.details.rule_basis}</p>}
                          <label>Giao trong bản tin cho
                            <input
                              value={assignmentDrafts[item.item_code] ?? item.assigned_to ?? ''}
                              maxLength={100}
                              onChange={event => setAssignmentDrafts(current => ({
                                ...current, [item.item_code]: event.target.value,
                              }))}
                              placeholder="Tên tài khoản / người nhận"
                            />
                          </label>
                          <div className="actions">
                            <button className="btn ghost" disabled={busy}
                              onClick={() => updateItem(item, { viewed: !item.viewed })}>
                              {item.viewed ? 'Đã xem · Bỏ đánh dấu' : 'Đánh dấu đã xem'}
                            </button>
                            <button className="btn ghost" disabled={busy}
                              onClick={() => updateItem(item, {
                                assigned_to: (assignmentDrafts[item.item_code] ?? item.assigned_to ?? '').trim() || null,
                              })}>
                              Lưu giao việc
                            </button>
                          </div>
                          {item.assigned_to && <p className="muted small">
                            Đang giao cho {item.assigned_to}{item.assigned_by ? ` · cập nhật bởi ${item.assigned_by}` : ''}
                          </p>}
                        </article>
                      ))}
                    </div>
                  </div>
                );
              })}
            </section>
          ))}
      </>}
    </div>
  );
}
