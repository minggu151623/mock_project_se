// ADM bật/tắt từng tính năng AI (kill switch). Tắt không ảnh hưởng quy trình lõi.
import { useEffect, useState } from 'react';
import { ai } from '../api.js';
import FallbackNotice from '../components/FallbackNotice.jsx';

export default function AdminFeatures() {
  const [items, setItems] = useState([]);
  const [reason, setReason] = useState({});
  const [error, setError] = useState(null);

  const load = () => ai.adminFeatures().then(r => setItems(r.items), setError);
  useEffect(() => { load(); }, []);

  const toggle = async f => {
    setError(null);
    try {
      await ai.toggleFeature(f.name, !f.enabled, reason[f.name] || '');
      setReason({ ...reason, [f.name]: '' });
      await load();
    } catch (e) {
      setError(e);
    }
  };

  return (
    <div>
      <h1>Quản lý tính năng AI</h1>
      <FallbackNotice error={error} />
      <table className="table">
        <thead><tr><th>Tính năng</th><th>Phần</th><th>Vai trò</th><th>Trạng thái</th><th>Lý do thay đổi</th><th /></tr></thead>
        <tbody>
          {items.map(f => (
            <tr key={f.name}>
              <td><strong>{f.title}</strong><div className="muted small code">{f.name}</div></td>
              <td>{f.owner}</td>
              <td>{f.roles.join(', ')}</td>
              <td><span className={`chip ${f.enabled ? 'chip-accepted' : 'chip-rejected'}`}>{f.enabled ? 'Bật' : 'Tắt'}</span></td>
              <td><input value={reason[f.name] || ''} maxLength={500} placeholder="Bắt buộc, ít nhất 3 ký tự"
                         onChange={e => setReason({ ...reason, [f.name]: e.target.value })} /></td>
              <td><button className={`btn ${f.enabled ? 'danger' : 'primary'}`}
                          disabled={(reason[f.name] || '').trim().length < 3}
                          onClick={() => toggle(f)}>{f.enabled ? 'Tắt' : 'Bật'}</button></td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
