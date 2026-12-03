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
const formatTime = value => value ? new Date(value).toLocaleString('vi-VN') : '—';

export default function MorningBulletin() {
  const [day, setDay] = useState(today);
  const [data, setData] = useState(null);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const [assignmentDrafts, setAssignmentDrafts] = useState({});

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
      const response = await ai.generateMorningBulletin();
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
            <strong>{formatNumber(bulletin.dashboard_counts.trips_overdue)}</strong>
          </article>
          <article className="card">
            <span className="muted small">Xe thuê quá hạn · Critical</span>
            <strong>{formatNumber(bulletin.dashboard_counts.rentals_overdue)}</strong>
          </article>
          <article className="card">
            <span className="muted small">Đơn đã xác nhận · Cần xử lý</span>
            <strong>{formatNumber(bulletin.dashboard_counts.orders_confirmed)}</strong>
          </article>
          <article className="card">
            <span className="muted small">Lô kho chờ nhập · Cần xử lý</span>
            <strong>{formatNumber(bulletin.source_counts.lots_waiting_receipt)}</strong>
          </article>
        </section>

        <p className="muted small">
          Tạo lúc {formatTime(bulletin.generated_at)} · Dữ liệu Core tại {formatTime(bulletin.data_as_of)}.
          {' '}Các số Critical và đơn đã xác nhận được đối chiếu với dashboard; lô chờ nhập lấy từ API danh sách vì dashboard chưa có chỉ số tương ứng.
        </p>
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
