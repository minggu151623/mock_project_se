import { useEffect, useState } from 'react';
import { ai, core } from './api.js';
import AdminFeatures from './pages/AdminFeatures.jsx';
import ChangeAnalysis from './pages/ChangeAnalysis.jsx';
import DailyReconcile from './pages/DailyReconcile.jsx';
import IncidentAssist from './pages/IncidentAssist.jsx';
import DemoSummary from './pages/DemoSummary.jsx';
import Home from './pages/Home.jsx';
import CustomerIntake from './pages/CustomerIntake.jsx';
import Login from './pages/Login.jsx';

// Mỗi phần đăng ký trang của mình ở đây, theo tên tính năng ở backend.
const PAGES = {
  demo_request_summary: { title: 'Tóm tắt yêu cầu (mẫu)', Component: DemoSummary },
  waa05_daily_reconcile: { title: 'Đối soát cuối ngày', Component: DailyReconcile },
  waa02_incident_assist: { title: 'Hỗ trợ xử lý sự cố', Component: IncidentAssist },
  waa04_change_analysis: { title: 'Phân tích đề nghị thay đổi', Component: ChangeAnalysis },
  ai1_customer_intake: { title: 'Tiếp nhận yêu cầu khách hàng', Component: CustomerIntake },
};

export default function App() {
  const [me, setMe] = useState(undefined);
  const [page, setPage] = useState('home');

  const load = () => ai.me().then(setMe, () => setMe(null));
  useEffect(() => { load(); }, []);

  if (me === undefined) return <p className="center muted">Đang tải…</p>;
  if (me === null) return <Login onLogin={load} />;

  const logout = async () => {
    try { await core.logout(); } finally { setMe(null); }
  };
  const current = PAGES[page];
  const isAdmin = me.roles.includes('ADM');

  return (
    <div className="shell">
      <aside className="side">
        <div className="brand"><span className="brand-mark">AI</span>Trợ lý AI</div>
        <nav>
          <button className={page === 'home' ? 'active' : ''} onClick={() => setPage('home')}>Tổng quan</button>
          {me.features.filter(f => PAGES[f.name]).map(f => (
            <button key={f.name} className={page === f.name ? 'active' : ''} disabled={!f.enabled}
                    onClick={() => setPage(f.name)}>{PAGES[f.name].title}</button>
          ))}
          {isAdmin && (
            <button className={page === 'admin' ? 'active' : ''} onClick={() => setPage('admin')}>Quản lý AI</button>
          )}
        </nav>
        <div className="side-foot">
          <div><strong>{me.username}</strong></div>
          <div className="muted small">{me.roles.join(', ')}</div>
          <button className="btn ghost small" onClick={logout}>Đăng xuất</button>
        </div>
      </aside>
      <main className="content">
        {page === 'home' && <Home me={me} onOpen={setPage} />}
        {page === 'admin' && isAdmin && <AdminFeatures />}
        {current && <current.Component me={me} />}
      </main>
    </div>
  );
}
