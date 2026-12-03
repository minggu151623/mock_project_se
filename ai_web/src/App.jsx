import { useEffect, useState } from 'react';
import { ai, core } from './api.js';
import AdminFeatures from './pages/AdminFeatures.jsx';
import ChangeAnalysis from './pages/ChangeAnalysis.jsx';
import ComplaintTriage from './pages/ComplaintTriage.jsx';
import RequestCompletion from './pages/RequestCompletion.jsx';
import DailyReconcile from './pages/DailyReconcile.jsx';
import IncidentAssist from './pages/IncidentAssist.jsx';
import DemoSummary from './pages/DemoSummary.jsx';
import Home from './pages/Home.jsx';
import CustomerIntake from './pages/CustomerIntake.jsx';
import Login from './pages/Login.jsx';
import DocCompare from './pages/knowledge/DocCompare.jsx';
import KnowledgeQA from './pages/knowledge/KnowledgeQA.jsx';
import RecordAssistant from './pages/knowledge/RecordAssistant.jsx';
import TemplateFinder from './pages/knowledge/TemplateFinder.jsx';
import AnalyticsQuery from './pages/analytics/AnalyticsQuery.jsx';
import MorningBulletin from './pages/analytics/MorningBulletin.jsx';
import QualityReport from './pages/analytics/QualityReport.jsx';
import DocumentDesk from './pages/DocumentDesk.jsx';

// Mỗi phần đăng ký trang của mình ở đây, theo tên tính năng ở backend.
const PAGES = {
  demo_request_summary: { title: 'Tóm tắt yêu cầu (mẫu)', Component: DemoSummary },
  waa05_daily_reconcile: { title: 'Đối soát cuối ngày', Component: DailyReconcile },
  waa02_incident_assist: { title: 'Hỗ trợ xử lý sự cố', Component: IncidentAssist },
  waa01_request_completion: { title: 'Hoàn thiện yêu cầu (Agent)', Component: RequestCompletion },
  waa03_complaint_triage: { title: 'Phân luồng khiếu nại', Component: ComplaintTriage },
  waa04_change_analysis: { title: 'Phân tích đề nghị thay đổi', Component: ChangeAnalysis },
  ai1_customer_intake: { title: 'Tiếp nhận yêu cầu khách hàng', Component: CustomerIntake },
  ai2_knowledge_qa: { title: 'Hỏi đáp quy định (OKA-01)', Component: KnowledgeQA },
  ai2_template_finder: { title: 'Tìm biểu mẫu (OKA-02)', Component: TemplateFinder },
  ai2_record_assistant: { title: 'Trợ lý hồ sơ (OKA-04)', Component: RecordAssistant },
  ai2_doc_compare: { title: 'So sánh phiên bản (OKA-03)', Component: DocCompare },
  maa01_query: { title: 'Hỏi số liệu vận hành', Component: AnalyticsQuery },
  maa02_morning_bulletin: { title: 'Bản tin đầu ngày', Component: MorningBulletin },
  ai3_document_processing: { title: 'Chứng từ thông minh', Component: DocumentDesk },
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
  const canReadUsage = isAdmin || me.roles.includes('MGR');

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
          {canReadUsage && <button className={page === 'quality' ? 'active' : ''} onClick={() => setPage('quality')}>Chất lượng AI</button>}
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
        {page === 'quality' && canReadUsage && <QualityReport />}
        {current && <current.Component me={me} />}
      </main>
    </div>
  );
}
