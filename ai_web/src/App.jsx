import { useEffect, useRef, useState } from 'react';
import { ai, core, onSessionChanged, setExpectedUser } from './api.js';
import AdminFeatures from './pages/AdminFeatures.jsx';
import ChangeAnalysis from './pages/ChangeAnalysis.jsx';
import ComplaintTriage from './pages/ComplaintTriage.jsx';
import RequestCompletion from './pages/RequestCompletion.jsx';
import DailyReconcile from './pages/DailyReconcile.jsx';
import IncidentAssist from './pages/IncidentAssist.jsx';
import DemoSummary from './pages/DemoSummary.jsx';
import { WorkspaceShell, WorkspaceHome } from './workspace/Workspace';
import { initialTool, openTool } from './workspace/navigation';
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
  const [page, setPage] = useState(initialTool);
  const [notice, setNotice] = useState(null);
  const shownUser = useRef(null);

  const show = next => {
    shownUser.current = next?.username || null;
    setExpectedUser(shownUser.current);
    setMe(next);
  };
  const load = () => ai.me().then(next => { setNotice(null); show(next); }, () => show(null));

  // Tab khác có thể đã đăng xuất hoặc đăng nhập người khác (cookie dùng chung). Kiểm tra lại khi quay lại tab
  // và khi dịch vụ AI báo phiên đã đổi; đổi người thì về bàn làm việc và xóa dữ liệu đang nhập của người cũ.
  const recheck = async () => {
    const before = shownUser.current;
    if (!before) return;
    let next = null;
    try { next = await ai.me(); } catch { next = null; }
    if (shownUser.current !== before) return;
    if (!next) {
      setNotice('Phiên đăng nhập đã kết thúc (có thể do đăng xuất ở tab khác). Đăng nhập lại để tiếp tục.');
      show(null);
    } else if (next.username !== before) {
      setNotice(`Trình duyệt đã đăng nhập tài khoản ${next.username} ở tab khác. Màn hình đã chuyển sang tài khoản này; `
        + `chưa có thao tác nào được gửi dưới tên ${next.username} từ tab này.`);
      openTool('home');
      show(next);
    } else {
      show(next);
    }
  };

  useEffect(() => { load(); }, []);
  useEffect(() => { const sync = () => setPage(initialTool()); window.addEventListener('popstate', sync); return () => window.removeEventListener('popstate', sync); }, []);
  useEffect(() => {
    const onVisible = () => { if (document.visibilityState === 'visible') recheck(); };
    window.addEventListener('focus', recheck);
    document.addEventListener('visibilitychange', onVisible);
    const off = onSessionChanged(recheck);
    return () => {
      window.removeEventListener('focus', recheck);
      document.removeEventListener('visibilitychange', onVisible);
      off();
    };
  }, []);

  const banner = notice && (
    <div className="notice notice-warn session-notice" role="alert">
      <strong>{notice}</strong>
      <button className="btn ghost small" onClick={() => setNotice(null)}>Đã hiểu</button>
    </div>
  );

  if (me === undefined) return <p className="center muted">Đang tải…</p>;
  if (me === null) return <>{banner}<Login onLogin={load} /></>;
  const logout = async () => { try { await core.logout(); } finally { setNotice(null); show(null); openTool('home'); } };
  const isAdmin = me.roles.includes('ADM');
  const canReadUsage = isAdmin || me.roles.includes('MGR');
  const current = PAGES[page];
  // Trang chỉ hiện khi vai trò hiện tại còn tính năng đó (vai trò có thể vừa đổi).
  const allowed = current && me.features.some(feature => feature.name === page && feature.enabled);
  return <WorkspaceShell me={me} pages={PAGES} page={page} onOpen={openTool} onLogout={logout}>
    {banner}
    {page === 'home' ? <WorkspaceHome me={me} pages={PAGES} onOpen={openTool}/> :
      page === 'admin' && isAdmin ? <AdminFeatures/> :
      page === 'quality' && canReadUsage ? <QualityReport/> :
      allowed ? <current.Component key={me.username} me={me}/> :
      <section className="card"><h1>Chức năng chưa khả dụng</h1><p>Chức năng này đang tắt hoặc không thuộc vai trò được cấp.</p><button className="btn primary" onClick={() => openTool('home')}>Về bàn làm việc</button></section>}
  </WorkspaceShell>;
}
