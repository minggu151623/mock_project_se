import { useEffect, useRef, useState } from 'react';
import { ai, request } from '../api';
import PendingActionCard from '../components/PendingActionCard';
import { availableGroups, openTool, portalOrigin, roleLabels, toolTitles } from './navigation';
import './workspace.css';

export function Icon({ name = 'grid', size = 19 }) {
  const paths = {
    grid: <><rect x="3" y="3" width="7" height="7" rx="1.5"/><rect x="14" y="3" width="7" height="7" rx="1.5"/><rect x="3" y="14" width="7" height="7" rx="1.5"/><rect x="14" y="14" width="7" height="7" rx="1.5"/></>,
    truck: <><path d="M3 5h12v12H3zM15 9h4l3 4v4h-7M5 17v2m14-2v2"/><circle cx="7" cy="18" r="2"/><circle cx="18" cy="18" r="2"/></>,
    briefcase: <><rect x="3" y="7" width="18" height="14" rx="2"/><path d="M8 7V3h8v4M3 12c6 3 12 3 18 0M12 12v4"/></>,
    book: <><path d="M12 5c-4-3-9-1-9-1v16s5-2 9 1c4-3 9-1 9-1V4s-5-2-9 1v16"/></>,
    file: <><path d="M14 2H5v20h14V7zM14 2v6h5M8 12h8M8 16h6"/></>,
    chart: <><path d="M3 3v18h18M7 16v-5M12 16V7M17 16V4"/></>,
    spark: <><path d="m12 3 2.8 6.2L21 12l-6.2 2.8L12 21l-2.8-6.2L3 12l6.2-2.8z"/></>,
    arrow: <path d="M5 12h14m-5-5 5 5-5 5"/>, external: <path d="M9 4H4v16h16v-5M13 3h8v8M10 14 21 3"/>, logout: <path d="M10 3H4v18h6m4-14 5 5-5 5M9 12h12"/>, menu: <path d="M4 6h16M4 12h16M4 18h16"/>, settings: <><circle cx="12" cy="12" r="3"/><path d="M12 2v4m0 12v4M2 12h4m12 0h4M5 5l3 3m8 8 3 3M5 19l3-3m8-8 3-3"/></>, check: <path d="m5 12 4 4L19 6"/>, refresh: <path d="M20 7V3l-3 3a8 8 0 1 0 2 11M20 3h-5"/>,
  };
  return <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.65" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">{paths[name] || paths.grid}</svg>;
}
const localDay = () => new Intl.DateTimeFormat('vi-VN', { timeZone: 'Asia/Ho_Chi_Minh', day: 'numeric', month: 'long', year: 'numeric' }).format(new Date());
export function WorkspaceShell({ me, pages, page, onOpen, onLogout, children }) {
  const groups = availableGroups(me, pages);
  const group = groups.find(group => group.tools.includes(page));
  const [mobile, setMobile] = useState(false);
  const panel = useRef(null);
  const admin = me.roles.includes('ADM');
  const usage = admin || me.roles.includes('MGR');
  useEffect(() => { setMobile(false); }, [page]);
  useEffect(() => {
    if (!mobile) return;
    const previous = document.activeElement;
    const controls = () => Array.from(panel.current?.querySelectorAll('a[href], button:not(:disabled), summary') || []).filter(item => item.getClientRects().length);
    controls()[0]?.focus();
    const close = event => {
      if (event.key === 'Escape') setMobile(false);
      if (event.key === 'Tab') {
        const items = controls(), first = items[0], last = items.at(-1);
        if (event.shiftKey && document.activeElement === first) { event.preventDefault(); last?.focus(); }
        else if (!event.shiftKey && document.activeElement === last) { event.preventDefault(); first?.focus(); }
      }
    };
    window.addEventListener('keydown', close);
    return () => { window.removeEventListener('keydown', close); previous?.focus(); };
  }, [mobile]);
  return <div className="aiw-shell">
    <a href="#aiw-main" className="aiw-skip">Đến nội dung</a>
    {mobile && <button className="aiw-scrim" aria-label="Đóng điều hướng" onClick={() => setMobile(false)}/>}
    <aside ref={panel} className={`aiw-side ${mobile ? 'is-open' : ''}`}>
      <button className="aiw-nav-close" aria-label="Đóng menu trợ lý" onClick={() => setMobile(false)}>×</button>
      <a className="aiw-brand" href={portalOrigin() + '/app'}><span><Icon name="truck" size={23}/></span><b>HỢP VẬN<small>KHÔNG GIAN LÀM VIỆC</small></b></a>
      <div className="aiw-company"><span>HV</span><div><strong>Hợp Vận Logistics</strong><small>Trợ lý công việc</small></div></div>
      <nav aria-label="Điều hướng trợ lý công việc"><button className={`aiw-nav ${page === 'home' ? 'is-active' : ''}`} onClick={() => onOpen('home')}><Icon name="grid"/><span>Bàn làm việc</span></button><p className="aiw-nav-label">KHÔNG GIAN NGHIỆP VỤ</p>
        {groups.map(item => <button key={item.id} className={`aiw-nav ${item.id === group?.id ? 'is-active' : ''}`} onClick={() => onOpen(item.tools[0])}><Icon name={item.icon}/><span>{item.title}</span></button>)}
        {(admin || usage) && <details className="aiw-admin" open={page === 'admin' || page === 'quality'}><summary><Icon name="settings"/> Quản trị & chất lượng</summary>{admin && <button onClick={() => onOpen('admin')}>Cấu hình AI</button>}{usage && <button onClick={() => onOpen('quality')}>Chất lượng & sử dụng</button>}</details>}
      </nav>
      <a className="aiw-return" href={portalOrigin() + '/app'}><Icon name="external" size={16}/> Về cổng nghiệp vụ</a>
      <div className="aiw-profile"><span>{me.username.slice(0, 1).toUpperCase()}</span><div><strong>{me.username}</strong><small>{me.roles.map(role => roleLabels[role] || role).join(' · ')}</small></div><button aria-label="Đăng xuất" onClick={onLogout}><Icon name="logout" size={17}/></button></div>
    </aside>
    <div className="aiw-body"><header className="aiw-top"><div><button className="aiw-menu" aria-label="Mở menu trợ lý" aria-expanded={mobile} onClick={() => setMobile(!mobile)}><Icon name="menu"/></button><span>Trợ lý công việc <span>/</span> <strong>{group?.title || (page === 'home' ? 'Bàn làm việc' : 'Quản trị')}</strong></span></div><span className="aiw-date">{localDay()}</span></header>
      <main id="aiw-main" className="aiw-main">
        {group && <div className="aiw-context"><div className="aiw-context-title"><Icon name={group.icon}/><span>{group.description}</span></div><nav aria-label="Công cụ trong nhóm">{group.tools.filter(name => name !== 'demo_request_summary').map(name => <button key={name} className={page === name ? 'is-current' : ''} aria-current={page === name ? 'page' : undefined} onClick={() => onOpen(name)}>{toolTitles[name] || pages[name].title}</button>)}{group.tools.includes('demo_request_summary') && <details className="aiw-more"><summary>Công cụ mẫu</summary><button onClick={() => onOpen('demo_request_summary')}>Tóm tắt yêu cầu (mẫu)</button></details>}</nav></div>}
        <div className="aiw-page" key={page + new URL(window.location.href).searchParams.get('record')}>{children}</div>
      </main>
    </div>
  </div>;
}

export function WorkspaceHome({ me, pages, onOpen }) {
  const groups = availableGroups(me, pages);
  const [revision, setRevision] = useState(0);
  const [data, setData] = useState({ loading: true });
  const [tab, setTab] = useState('issues');
  const [action, setAction] = useState(null);
  const review = useRef(null);
  const [record, setRecord] = useState('');
  const [tool, setTool] = useState(() => groups.flatMap(group => group.tools).find(name => ['waa01_request_completion', 'waa02_incident_assist', 'ai2_record_assistant', 'waa04_change_analysis'].includes(name)) || '');
  useEffect(() => {
    let active = true;
    setData({ loading: true });
    const reconAllowed = me.features.some(feature => feature.name === 'waa05_daily_reconcile' && feature.enabled);
    Promise.allSettled([request('/ai/pending-actions?status=PENDING'), reconAllowed ? ai.reconcileIssues('OPEN') : Promise.resolve({ items: [] }), me.roles.some(role => ['MGR', 'SAL', 'DSP', 'FIN', 'WHS'].includes(role)) ? request('/api/fe2/dashboard') : Promise.resolve({ metrics: [] })]).then(results => {
      if (!active) return;
      const [pending, issues, metrics] = results;
      setData({ loading: false, pending: pending.status === 'fulfilled' ? pending.value.items.filter(action => new Date(action.expires_at) > new Date()) : [], issues: issues.status === 'fulfilled' ? issues.value.items : [], metrics: metrics.status === 'fulfilled' ? metrics.value.metrics : [], pendingError: pending.status === 'rejected', issuesError: issues.status === 'rejected', metricsError: metrics.status === 'rejected', errors: results.filter(result => result.status === 'rejected').map(result => result.reason.message), at: new Date() });
    });
    return () => { active = false; };
  }, [me.username, revision]);
  const pending = data.pending || [], issues = data.issues || [];
  const canOpen = name => me.features.some(feature => feature.name === name && feature.enabled);
  const priority = me.roles.includes('SAL') ? 'requests_unassigned' : me.roles.includes('DSP') ? 'trips_overdue' : me.roles.includes('WHS') ? 'lots_stock' : 'receivables_balance';
  const metric = data.metrics?.find(item => item.metric === priority);
  const inspect = item => { setAction(item); requestAnimationFrame(() => review.current?.scrollIntoView({ behavior: window.matchMedia('(prefers-reduced-motion: reduce)').matches ? 'instant' : 'smooth', block: 'start' })); };
  const time = data.at?.toLocaleTimeString('vi-VN', { hour: '2-digit', minute: '2-digit', timeZone: 'Asia/Ho_Chi_Minh' });
  return <div className="aiw-home">
    <div className="aiw-heading"><div><p className="aiw-kicker">{me.roles.map(role => roleLabels[role] || role).join(' · ').toUpperCase()}</p><h1>Công việc của bạn</h1><p>Hồ sơ cần kiểm tra, đề xuất chờ xác nhận và trợ lý theo nghiệp vụ.</p></div><button className="aiw-refresh" disabled={data.loading} onClick={() => setRevision(value => value + 1)}><Icon name="refresh" size={16}/> Làm mới</button></div>
    <div className="aiw-update">{time ? `Cập nhật lúc ${time} · Theo quyền của ${me.username}` : 'Đang đọc dữ liệu công việc…'}</div>
    {data.errors?.length > 0 && <p className="banner banner-high" role="alert">Một số nguồn chưa tải được. {data.errors.join(' ')}</p>}
    <div className="aiw-kpis"><div><span>Đề xuất chờ bạn xác nhận</span><strong>{data.loading || data.pendingError ? '—' : pending.length}</strong><small>Chưa ghi vào hồ sơ nghiệp vụ</small></div><div><span>Ngoại lệ đang mở hôm nay</span><strong>{data.loading || data.issuesError ? '—' : issues.length}</strong><small>Theo lần đối soát đã chạy</small></div><div><span>Cần kiểm tra trước khi chốt</span><strong>{data.loading || data.issuesError ? '—' : issues.filter(item => item.blocks_close).length}</strong><small>Mục được đánh dấu chặn đóng ngày</small></div><div><span>{metric?.title || 'Nhóm nghiệp vụ được cấp'}</span><strong>{metric ? (priority === 'receivables_balance' ? new Intl.NumberFormat('vi-VN').format(metric.value) : metric.value) : data.loading || data.metricsError ? '—' : groups.length}{metric && priority === 'receivables_balance' && <em>VND</em>}</strong><small>{metric ? 'Số liệu từ hệ thống nghiệp vụ' : 'Theo quyền truy cập hiện tại'}</small></div></div>
    <div className="aiw-home-grid"><section className="aiw-card aiw-inbox"><header><div><p className="aiw-kicker">CẦN THEO DÕI</p><h2>Hộp công việc</h2></div><span>{localDay()}</span></header><div className="aiw-inbox-tabs"><button aria-pressed={tab === 'issues'} className={tab === 'issues' ? 'is-current' : ''} onClick={() => setTab('issues')}>Ngoại lệ <span>{issues.length}</span></button><button aria-pressed={tab === 'pending'} className={tab === 'pending' ? 'is-current' : ''} onClick={() => setTab('pending')}>Chờ xác nhận <span>{pending.length}</span></button></div>
      {data.loading ? <p className="aiw-empty">Đang tải công việc…</p> : (tab === 'issues' && data.issuesError) || (tab === 'pending' && data.pendingError) ? <p className="aiw-empty" role="alert">Chưa tải được danh sách. Hãy bấm Làm mới để thử lại.</p> : tab === 'issues' ? <><div className="aiw-issue-list">{issues.slice(0, 6).map(item => <div key={item.code}><span className={`aiw-severity ${item.severity === 'HIGH' ? 'is-high' : ''}`}>{item.severity === 'HIGH' ? 'Cao' : item.severity === 'MEDIUM' ? 'Vừa' : 'Thấp'}</span><div><strong>{item.title || item.rule_code}</strong><small>{item.ref_code} · {roleLabels[item.owner_role] || item.owner_role}{item.blocks_close ? ' · Chặn đóng ngày' : ''}</small></div><button aria-label={`Xem đối soát ${item.ref_code}`} onClick={() => onOpen('waa05_daily_reconcile')}><Icon name="arrow" size={17}/></button></div>)}</div>{!issues.length && <div className="aiw-empty"><Icon name="check" size={26}/><strong>Chưa có ngoại lệ đã ghi nhận hôm nay</strong><p>Chạy đối soát để kiểm tra dữ liệu hiện tại.</p>{canOpen('waa05_daily_reconcile') && <button onClick={() => onOpen('waa05_daily_reconcile')}>Mở đối soát <Icon name="arrow" size={15}/></button>}</div>}{issues.length > 6 && <button className="aiw-list-more" onClick={() => onOpen('waa05_daily_reconcile')}>Xem toàn bộ {issues.length} ngoại lệ <Icon name="arrow" size={15}/></button>}</> : <><div className="aiw-pending-list">{pending.map(item => <div key={item.code}><span className="aiw-row-icon"><Icon name="file" size={18}/></span><div><strong>{item.summary || 'Đề xuất cập nhật hồ sơ'}</strong><small>{item.code} · Hết hạn {new Date(item.expires_at).toLocaleTimeString('vi-VN', { hour: '2-digit', minute: '2-digit', timeZone: 'Asia/Ho_Chi_Minh' })}</small></div><button onClick={() => inspect(item)}>Xem đề xuất</button></div>)}</div>{!pending.length && <div className="aiw-empty"><Icon name="check" size={26}/><strong>Không có đề xuất chờ bạn xác nhận</strong><p>Các bản nháp cần ghi vào nghiệp vụ sẽ xuất hiện tại đây.</p></div>}</>}
    </section><aside className="aiw-home-side"><section className="aiw-launcher"><span className="aiw-launcher-icon"><Icon name="spark" size={21}/></span><p className="aiw-kicker">LÀM VIỆC THEO HỒ SƠ</p><h2>Bắt đầu từ một mã hồ sơ</h2><p>Mở đúng trợ lý với ngữ cảnh đang xử lý.</p>{tool ? <form onSubmit={event => { event.preventDefault(); onOpen(tool, record.trim().toUpperCase()); }}><label>Công việc<select value={tool} onChange={event => setTool(event.target.value)}>{groups.flatMap(group => group.tools).filter(name => ['waa01_request_completion', 'waa02_incident_assist', 'ai2_record_assistant', 'waa04_change_analysis'].includes(name)).map(name => <option key={name} value={name}>{toolTitles[name]}</option>)}</select></label><label>Mã hồ sơ<input value={record} onChange={event => setRecord(event.target.value)} placeholder={tool === 'waa01_request_completion' ? 'REQ-000030' : tool === 'waa02_incident_assist' ? 'TRP-000001' : 'ORD-000001'} pattern={tool === 'waa01_request_completion' ? '[Rr][Ee][Qq]-[0-9]{6}' : tool === 'waa02_incident_assist' ? '[Tt][Rr][Pp]-[0-9]{6}' : '[A-Za-z]{3}-[0-9]{6}'} required/></label><button className="btn primary" disabled={!tool}>Mở trợ lý <Icon name="arrow" size={16}/></button></form> : <button className="btn primary" onClick={() => onOpen(groups[0]?.tools[0] || 'admin')}>Mở công cụ được cấp</button>}</section><section className="aiw-rule-note"><Icon name="check" size={18}/><div><strong>Bạn kiểm tra trước khi xác nhận</strong><p>AI chuẩn bị đề xuất. Quyền duyệt và dữ liệu nghiệp vụ được kiểm tra tại hệ thống.</p></div></section></aside></div>
    <section className="aiw-spaces"><div className="aiw-section-heading"><div><p className="aiw-kicker">KHÔNG GIAN NGHIỆP VỤ</p><h2>Chọn theo công việc</h2></div></div><div>{groups.map(group => <button key={group.id} onClick={() => onOpen(group.tools[0])}><span className="aiw-space-icon"><Icon name={group.icon} size={22}/></span><strong>{group.title}</strong><p>{group.description}</p><span className="aiw-space-link">Mở không gian <Icon name="arrow" size={15}/></span></button>)}</div></section>
    {action && <div ref={review} className="aiw-action-review"><button className="btn ghost" onClick={() => { setAction(null); setRevision(value => value + 1); }}>Đóng đề xuất và làm mới</button><PendingActionCard key={action.code} action={action}/></div>}
  </div>;
}
