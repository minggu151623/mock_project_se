import { useEffect, useRef, useState } from 'react';
import { NavLink, useLocation } from 'react-router-dom';
import { ArrowRight, ArrowUpRight, BriefcaseBusiness, ChartNoAxesCombined, ChevronDown, CircleCheck, Clock3, LayoutDashboard, LogOut, Menu, RefreshCw, Settings2, Sparkles, Truck, Wallet, X } from 'lucide-react';
import { api, human, money } from '../api';
import { label } from '../fe2/operations';
import { aiLink, hasRole, recordPath, roleNames, visibleGroups, workGroups } from './navigation';
import AiInbox from '../ai/AiInbox';
import { AiSuggestButton } from '../ai/AiAssist';
import './workspace.css';

const icons = { briefcase: BriefcaseBusiness, truck: Truck, wallet: Wallet, chart: ChartNoAxesCombined, settings: Settings2 };
const fmtTime = time => new Date(time).toLocaleTimeString('vi-VN', { timeZone: 'Asia/Ho_Chi_Minh', hour: '2-digit', minute: '2-digit' });
const day = () => new Intl.DateTimeFormat('vi-VN', { timeZone: 'Asia/Ho_Chi_Minh', weekday: 'long', day: 'numeric', month: 'long', year: 'numeric' }).format(new Date());

export function StaffShell({ me, onLogout, children }) {
  const location = useLocation();
  const groups = visibleGroups(me);
  const active = groups.find(group => group.links.some(([, path]) => location.pathname === `/app/${path}`));
  const [expanded, setExpanded] = useState(active?.id || '');
  const [mobile, setMobile] = useState(false);
  const panel = useRef(null);
  useEffect(() => { setMobile(false); setExpanded(active?.id || ''); }, [location.pathname]);
  useEffect(() => {
    if (!mobile) return;
    const previous = document.activeElement;
    const controls = () => Array.from(panel.current?.querySelectorAll('a[href], button:not(:disabled)') || []).filter(item => item.getClientRects().length);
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
  const title = active?.links.find(([, path]) => location.pathname === `/app/${path}`)?.[0] || 'Bàn làm việc';
  const currentRoles = (me.roles || []).map(role => roleNames[role] || role).join(' · ');
  return <div className="staff-portal">
    <a href="#staff-main" className="staff-skip">Đến nội dung</a>
    {mobile && <button className="staff-scrim" aria-label="Đóng điều hướng" onClick={() => setMobile(false)} />}
    <aside ref={panel} className={`staff-side ${mobile ? 'is-open' : ''}`}>
      <button className="staff-nav-close" aria-label="Đóng menu nhân viên" onClick={() => setMobile(false)}><X size={20}/></button>
      <NavLink to="/app" className="staff-brand"><span><Truck size={23}/></span><b>HỢP VẬN<small>KHÔNG GIAN LÀM VIỆC</small></b></NavLink>
      <div className="staff-company"><span className="staff-company-avatar">HV</span><div><strong>Hợp Vận Logistics</strong><small>Cổng nhân viên</small></div></div>
      <nav aria-label="Điều hướng nhân viên" className="staff-nav">
        <NavLink end to="/app" className={({ isActive }) => `staff-nav-item ${isActive ? 'is-active' : ''}`}><LayoutDashboard size={18}/><span>Bàn làm việc</span></NavLink>
        <div className="staff-nav-label">NGHIỆP VỤ</div>
        {groups.map(group => { const Icon = icons[group.icon]; const open = expanded === group.id; return <div className="staff-nav-group" key={group.id}>
          <button className={`staff-nav-item ${active?.id === group.id ? 'is-active' : ''}`} onClick={() => setExpanded(open ? '' : group.id)} aria-expanded={open} aria-controls={`staff-nav-${group.id}`}><Icon size={18}/><span>{group.title}</span><ChevronDown size={15} className={open ? 'rotated' : ''}/></button>
          {open && <div className="staff-subnav" id={`staff-nav-${group.id}`}>{group.links.map(([label, path]) => <NavLink key={path} to={`/app/${path}`} className={({ isActive }) => isActive ? 'is-current' : ''}>{label}</NavLink>)}</div>}
        </div>; })}
        <div className="staff-nav-label">HỖ TRỢ CÔNG VIỆC</div>
        <a className="staff-nav-item staff-ai-nav" href={aiLink()} target="_blank" rel="noreferrer"><Sparkles size={18}/><span>Trợ lý công việc</span><ArrowUpRight size={14}/></a>
      </nav>
      <div className="staff-profile"><div className="staff-avatar">{(me.full_name || me.username).slice(0, 1)}</div><div><strong>{me.full_name || me.username}</strong><small>{currentRoles}</small></div><button aria-label="Đăng xuất" onClick={onLogout}><LogOut size={17}/></button></div>
    </aside>
    <div className="staff-body">
      <header className="staff-top"><div><button className="staff-menu" aria-label={mobile ? 'Đóng menu' : 'Mở menu nhân viên'} aria-expanded={mobile} onClick={() => setMobile(!mobile)}>{mobile ? <X size={21}/> : <Menu size={21}/>}</button><span>Không gian làm việc <span className="staff-divider">/</span> <strong>{title}</strong></span></div><span className="staff-date">{day()}</span></header>
      <main id="staff-main" className="staff-main">{children}</main>
    </div>
  </div>;
}

const metricPriority = {
  MGR: ['orders_in_progress', 'trips_overdue', 'receivables_balance', 'receivables_overdue'],
  SAL: ['requests_unassigned', 'orders_confirmed', 'orders_in_progress', 'receivables_balance'],
  DSP: ['trips_active', 'trips_overdue', 'vehicles_in_use', 'rentals_overdue'],
  WHS: ['lots_stock'],
  FIN: ['receivables_balance', 'receivables_overdue', 'orders_in_progress', 'orders_confirmed'],
};
const moneyMetrics = new Set(['receivables_balance', 'payments_period']);
const urgency = ['trips_overdue', 'rentals_overdue', 'receivables_overdue', 'requests_unassigned', 'vehicles_maintenance'];
const metricName = { receivables_overdue: 'Đơn quá hạn thanh toán', requests_unassigned: 'Yêu cầu chưa phân công', orders_confirmed: 'Đơn chờ thực hiện', trips_overdue: 'Chuyến quá hạn', vehicles_in_use: 'Xe đang sử dụng', receivables_balance: 'Còn phải thu', lots_stock: 'Lô đang còn hàng' };
const contexts = {
  SAL: { subtitle: 'Tiếp nhận yêu cầu, theo dõi báo giá và chăm sóc hồ sơ khách hàng.', metric: 'requests_unassigned', title: 'Yêu cầu cần tiếp nhận', action: 'Tiếp nhận yêu cầu', to: '/app/yeu-cau' },
  MGR: { subtitle: 'Theo dõi tiến độ vận hành và những điểm cần quyết định.', metric: 'orders_in_progress', title: 'Đơn hàng đang thực hiện', action: 'Xem báo cáo', to: '/app/dashboard' },
  DSP: { subtitle: 'Theo dõi chuyến xe, lịch bàn giao và xử lý tình huống phát sinh.', metric: 'trips_active', title: 'Chuyến đang thực hiện', action: 'Mở điều phối', to: '/app/van-tai' },
  WHS: { subtitle: 'Theo dõi lô hàng, nhập xuất và xử lý chứng từ kho.', metric: 'lots_stock', title: 'Lô hàng đang lưu kho', action: 'Mở kho hàng', to: '/app/kho' },
  FIN: { subtitle: 'Theo dõi công nợ, khoản thu và các đơn đến hạn thanh toán.', metric: 'receivables_overdue', title: 'Công nợ cần theo dõi', action: 'Mở thanh toán', to: '/app/thanh-toan' },
};
export function StaffHome({ me }) {
  const role = ['MGR', 'SAL', 'DSP', 'WHS', 'FIN'].find(role => me.roles?.includes(role));
  const context = contexts[role];
  const [revision, setRevision] = useState(0);
  const [state, setState] = useState({ loading: true });
  const [tab, setTab] = useState('');
  const [detail, setDetail] = useState({ loading: true });
  useEffect(() => {
    if (!context) { setState({ loading: false }); return; }
    let active = true;
    setState({ loading: true });
    api('/fe2/dashboard').then(data => { if (active) setState({ data, loading: false, at: new Date() }); }, error => { if (active) setState({ error, loading: false }); });
    return () => { active = false; };
  }, [me.username, role, revision]);
  const metrics = state.data?.metrics || [];
  const available = metrics.filter(metric => !metric.period);
  const priorities = [...new Set([...(metricPriority[role] || []), ...available.map(item => item.metric)])];
  const cards = priorities.map(name => available.find(item => item.metric === name)).filter(Boolean).slice(0, 4);
  const selected = available.some(item => item.metric === tab) ? tab : context?.metric;
  useEffect(() => {
    if (!selected || !state.data) return;
    let active = true;
    setDetail({ loading: true });
    api(`/fe2/dashboard/${encodeURIComponent(selected)}?limit=6`).then(data => { if (active) setDetail({ data, loading: false }); }, error => { if (active) setDetail({ error, loading: false }); });
    return () => { active = false; };
  }, [selected, state.data, revision]);
  if (!context) return <div className="staff-admin-home"><div className="staff-heading"><div><p className="staff-kicker">QUẢN TRỊ HỆ THỐNG</p><h1>Bàn làm việc</h1><p>Quản lý truy cập, danh mục và nội dung của Hợp Vận.</p></div></div><div className="staff-admin-links">{visibleGroups(me).flatMap(group => group.links).map(([title, path]) => <NavLink key={path} to={`/app/${path}`}><Settings2 size={20}/><strong>{title}</strong><ArrowRight size={18}/></NavLink>)}</div></div>;
  return <div className="staff-home">
    <div className="staff-heading"><div><p className="staff-kicker">{roleNames[role]?.toUpperCase()} · HỢP VẬN</p><h1>Bàn làm việc</h1><p>{context.subtitle}</p></div><NavLink className="btn btn-primary" to={context.to}>{context.action}<ArrowRight size={16}/></NavLink></div>
    <div className="staff-update"><span><Clock3 size={14}/> {state.at ? `Cập nhật lúc ${fmtTime(state.at)} · Dữ liệu hiện tại` : 'Dữ liệu từ hệ thống nghiệp vụ'}</span><button onClick={() => setRevision(value => value + 1)} disabled={state.loading}><RefreshCw size={14} className={state.loading ? 'staff-spin' : ''}/> Làm mới</button></div>
    {state.error && <div className="staff-error" role="alert">Không tải được tổng quan. {state.error.message} <button onClick={() => setRevision(value => value + 1)}>Thử lại</button></div>}
    <div className={`staff-kpis ${cards.length < 4 ? 'staff-kpis-short' : ''}`} aria-busy={state.loading}>
      {state.loading ? Array.from({ length: 4 }, (_, i) => <div className="staff-kpi staff-skeleton" key={i}><span>Đang tải số liệu…</span><b>—</b></div>) : cards.map(metric => <NavLink key={metric.metric} className={`staff-kpi ${moneyMetrics.has(metric.metric) ? 'staff-kpi-money' : ''} ${urgency.includes(metric.metric) && metric.value > 0 ? 'has-alert' : ''}`} to={`/app/dashboard?metric=${metric.metric}`}><div><span>{metricName[metric.metric] || metric.title}</span><ArrowUpRight size={16}/></div><strong>{moneyMetrics.has(metric.metric) ? money(metric.value) : new Intl.NumberFormat('vi-VN').format(metric.value)}</strong><small>{urgency.includes(metric.metric) ? (metric.value > 0 ? 'Cần theo dõi' : 'Chưa có mục cần xử lý') : 'Theo dữ liệu hiện tại'}</small></NavLink>)}
    </div>
    <div className="staff-workgrid">
      <section className="staff-card staff-records"><div className="staff-card-head"><div><p className="staff-kicker">HỒ SƠ NGHIỆP VỤ</p><h2>{tab ? (metricName[selected] || available.find(item => item.metric === selected)?.title) : context.title}</h2></div><NavLink to={`/app/dashboard?metric=${selected}`} className="staff-text-link">Xem tất cả <ArrowUpRight size={15}/></NavLink></div>
        <div className="staff-record-tabs" aria-label="Nhóm hồ sơ">{[context.metric, ...urgency].filter((name, i, all) => all.indexOf(name) === i && available.some(metric => metric.metric === name)).slice(0, 3).map(name => <button key={name} aria-pressed={selected === name} className={selected === name ? 'is-current' : ''} onClick={() => setTab(name)}>{metricName[name] || available.find(item => item.metric === name)?.title}</button>)}</div>
        {detail.loading && !state.error && <p className="staff-empty" role="status">Đang tải hồ sơ…</p>}
        {detail.error && <p className="staff-empty" role="alert">{detail.error.message}</p>}
        {detail.data && <><div className="staff-table-wrap"><table><thead><tr><th scope="col">Hồ sơ</th><th scope="col">Dịch vụ / Liên kết</th><th scope="col">Trạng thái</th><th scope="col"><span className="staff-visually-hidden">Hỗ trợ</span></th></tr></thead><tbody>{detail.data.items?.map((row, i) => <tr key={row.code || row.id || i}><td><NavLink to={recordPath(row.code)} className="staff-code">{row.code || row.plate_number}</NavLink></td><td>{row.service_type ? human(row.service_type) : row.order_code || row.customer_code || row.plate_number || '—'}</td><td><span className={`staff-status status-${row.status}`}>{label(row.status)}</span></td><td><AiSuggestButton code={row.code} status={row.status}/>{row.code?.startsWith('REQ-') && hasRole(me, ['SAL']) ? <a className="staff-inline-ai" href={aiLink('waa01_request_completion', row.code)} target="_blank" rel="noreferrer"><Sparkles size={14}/> Hỗ trợ</a> : row.code?.startsWith('TRP-') && hasRole(me, ['DSP', 'MGR']) ? <a className="staff-inline-ai" href={aiLink('waa02_incident_assist', row.code)} target="_blank" rel="noreferrer"><Sparkles size={14}/> Sự cố</a> : <ArrowUpRight size={14}/>}</td></tr>)}</tbody></table></div>{!detail.data.items?.length && <div className="staff-empty"><CircleCheck size={25}/><strong>Không có hồ sơ trong nhóm này</strong><span>Chuyển nhóm hoặc mở báo cáo để xem thêm.</span></div>}</>}
      </section>
      <aside className="staff-rightcol"><section className="staff-card staff-attention"><div className="staff-card-head"><div><p className="staff-kicker">CẦN CHÚ Ý</p><h2>Công việc cần theo dõi</h2></div><span className="staff-small-dot"/></div><div className="staff-attention-list">{available.filter(metric => urgency.includes(metric.metric)).map(metric => <NavLink key={metric.metric} to={`/app/dashboard?metric=${metric.metric}`}><span className={`staff-alert-count ${metric.value > 0 ? 'has-count' : ''}`}>{metric.value}</span><div><strong>{metricName[metric.metric] || metric.title}</strong><small>{metric.value > 0 ? 'Mở danh sách để kiểm tra' : 'Hiện không có mục cần xử lý'}</small></div><ArrowRight size={15}/></NavLink>)}{!state.loading && !available.some(metric => urgency.includes(metric.metric)) && <p className="staff-muted">Theo dõi lô hàng và kiểm tra phiếu nhập, xuất trên màn Kho.</p>}</div></section>
      <section className="staff-assistant"><div className="staff-assistant-icon"><Sparkles size={20}/></div><p className="staff-kicker">TRỢ LÝ CÔNG VIỆC</p><h2>{role === 'SAL' ? 'Làm rõ yêu cầu trước khi báo giá' : role === 'DSP' ? 'Có tình huống cần xử lý?' : 'Kiểm tra trước khi kết thúc ngày'}</h2><p>{role === 'SAL' ? 'Mở hỗ trợ ngay trên mã yêu cầu. Trợ lý đọc hồ sơ và chuẩn bị bản nháp để bạn duyệt.' : 'Đối soát dữ liệu, tìm quy định và chuẩn bị phương án xử lý theo quyền của bạn.'}</p><AiInbox me={me} revision={revision}/><a href={aiLink(role === 'SAL' ? 'waa01_request_completion' : role === 'DSP' ? 'waa02_incident_assist' : 'waa05_daily_reconcile')} target="_blank" rel="noreferrer">Mở trợ lý <ArrowUpRight size={16}/></a></section></aside>
    </div>
  </div>;
}
export function StaffRouteGuard({ me, children }) {
  const path = useLocation().pathname.replace(/^\/app\/?/, '');
  const route = workGroups.flatMap(group => group.links).find(([, route]) => route === path);
  return route && !hasRole(me, route[2]) ? <section className="staff-card staff-empty" role="alert"><h1>Không có quyền truy cập</h1><p>Chức năng này không thuộc vai trò được cấp cho tài khoản của bạn.</p><NavLink to="/app">Về bàn làm việc</NavLink></section> : children;
}
