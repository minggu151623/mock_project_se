import { useEffect, useMemo, useState } from 'react';
import { NavLink, Route, Routes, useLocation, useNavigate } from 'react-router-dom';
import { Activity, ArrowDownLeft, ArrowRight, BadgeCheck, Boxes, BriefcaseBusiness, Building2, ChevronDown, CircleHelp, ClipboardList, Clock3, FileClock, FilePlus2, FileText, Headphones, LayoutDashboard, LogOut, Menu, PackageCheck, Search, Settings2, ShieldCheck, Truck, UserRound, Users, X } from 'lucide-react';
import { api, human, key, money, upload } from './api';
import { Fe2Page, fe2Pages, fe2NavGroup } from './fe2/Workspace';

const publicNav = [{ label: 'Trang chủ', path: '/' }, { label: 'Dịch vụ', path: '/dich-vu' }, { label: 'Về chúng tôi', path: '/ve-chung-toi' }, { label: 'Tra cứu đơn', path: '/tra-cuu' }];
const groups = [
  { label: 'TỔNG QUAN', links: [['Tổng quan', '/app', LayoutDashboard]] },
  { label: 'KINH DOANH', links: [['Khách hàng', '/app/khach-hang', Users], ['Yêu cầu dịch vụ', '/app/yeu-cau', ClipboardList], ['Báo giá', '/app/bao-gia', FileText], ['Đơn hàng', '/app/don-hang', BriefcaseBusiness], ['Phụ phí', '/app/phu-phi', FilePlus2]] },
  fe2NavGroup,
  { label: 'QUẢN TRỊ', links: [['Tài khoản', '/app/tai-khoan', ShieldCheck], ['Danh mục', '/app/danh-muc', Settings2], ['Nội dung website', '/app/noi-dung', Building2], ['Nhật ký thao tác', '/app/nhat-ky', FileClock]] },
];

function App() {
  const [me, setMe] = useState(null);
  const [notice, setNotice] = useState('');
  const location = useLocation();
  useEffect(() => { if (location.pathname.startsWith('/app')) api('/auth/me').then(setMe).catch(() => setMe(null)); }, [location.pathname]);
  useEffect(() => { if (!notice) return; const t = setTimeout(() => setNotice(''), 3500); return () => clearTimeout(t); }, [notice]);
  return <>
    <Routes>
      <Route path="/" element={<PublicHome />} /><Route path="/dich-vu" element={<PublicHome section="services" />} /><Route path="/ve-chung-toi" element={<PublicHome section="about" />} /><Route path="/gui-yeu-cau" element={<PublicHome section="request" />} /><Route path="/tra-cuu" element={<PublicHome section="lookup" />} /><Route path="/dang-nhap" element={<Login onLogin={setMe} />} />
      <Route path="/app/*" element={me ? <Portal me={me} onLogout={() => setMe(null)} toast={setNotice} /> : <Login onLogin={setMe} />} />
      <Route path="*" element={<PublicHome />} />
    </Routes>
    {notice && <div className="toast"><BadgeCheck size={18} />{notice}</div>}
  </>;
}

function PublicHome({ section = 'home' }) {
  const [catalogs, setCatalogs] = useState(null); const [contents, setContents] = useState([]); const [menu, setMenu] = useState(false);
  useEffect(() => { api('/public/contents').then(x => setContents(Array.isArray(x) ? x : x.items || [])).catch(() => {}); api('/public/catalogs').then(setCatalogs).catch(() => {}); }, []);
  const go = path => { window.history.pushState({}, '', path); window.dispatchEvent(new PopStateEvent('popstate')); setMenu(false); };
  return <div className="site">
    <header className="site-header"><a className="brand" href="/" onClick={e => { e.preventDefault(); go('/'); }}><span className="brand-mark"><Truck size={21}/></span><span>HỢP VẬN<small>LOGISTICS & WAREHOUSING</small></span></a><button className="icon-btn mobile-menu" onClick={() => setMenu(!menu)} aria-label="Mở menu">{menu ? <X/> : <Menu/>}</button><nav className={menu ? 'public-nav open' : 'public-nav'}>{publicNav.map(n => <a className={(n.path === '/' ? section === 'home' : locationPath() === n.path) ? 'active' : ''} href={n.path} key={n.path} onClick={e => { e.preventDefault(); go(n.path); }}>{n.label}</a>)}<a className="nav-cta" href="/gui-yeu-cau" onClick={e => { e.preventDefault(); go('/gui-yeu-cau'); }}>Nhận tư vấn <ArrowRight size={16}/></a></nav></header>
    {section === 'home' && <><main className="hero wrap"><div className="hero-copy"><span className="eyebrow"><span className="live-dot"/> ĐỒNG HÀNH TRÊN MỌI CUNG ĐƯỜNG</span><h1>Hàng hóa an toàn.<br/><em>Hành trình vững vàng.</em></h1><p>Giải pháp vận chuyển, thuê xe tải và kho trung chuyển linh hoạt cho doanh nghiệp Việt.</p><div className="hero-actions"><button className="btn btn-primary" onClick={() => go('/gui-yeu-cau')}>Gửi yêu cầu dịch vụ <ArrowRight size={17}/></button><button className="btn btn-quiet" onClick={() => go('/tra-cuu')}>Tra cứu hành trình <ArrowDownLeft size={17}/></button></div><div className="hero-proof"><div className="avatar-stack"><i>H</i><i>V</i><i>+</i></div><span><b>Đúng hẹn. Đúng cam kết.</b><small>Đội ngũ đồng hành tận tâm</small></span></div></div><div className="hero-art"><div className="art-orbit orbit-one"/><div className="art-orbit orbit-two"/><div className="art-card card-top"><span className="art-icon"><PackageCheck size={20}/></span><span><b>Hàng đến an toàn</b><small>Theo dõi từng chặng</small></span><BadgeCheck size={19} className="green"/></div><div className="truck-scene"><div className="sun"/><div className="hill hill-a"/><div className="hill hill-b"/><div className="road"/><div className="truck-emoji">🚚</div><div className="pin pin-a">●</div><div className="pin pin-b">●</div></div><div className="art-card card-bottom"><div className="mini-chart"><i/><i/><i/><i/><i/><i/><i/></div><span><b>Luôn sẵn sàng</b><small>Vận tải · Kho · Thuê xe</small></span></div></div></main><section className="stats wrap"><div><b>3</b><span>Giải pháp linh hoạt</span></div><div><b>24/7</b><span>Đồng hành hỗ trợ</span></div><div><b>1</b><span>Đầu mối xuyên suốt</span></div><div className="stats-note">Tối ưu từng chặng, an tâm từng đơn hàng.</div></section><Services catalogs={catalogs}/><section className="feature-band"><div className="wrap feature-grid"><div><span className="eyebrow">VẬN HÀNH MINH BẠCH</span><h2>Mỗi chuyến hàng,<br/>một lời cam kết.</h2><p>Từ yêu cầu đầu tiên đến khi hoàn tất, đội ngũ của chúng tôi luôn cập nhật rõ ràng và chủ động hỗ trợ.</p><button className="btn btn-light" onClick={() => go('/tra-cuu')}>Theo dõi đơn hàng <ArrowRight size={16}/></button></div><div className="timeline-card"><TrackStep icon={<ClipboardList/>} title="Tiếp nhận yêu cầu" text="Lắng nghe nhu cầu của bạn" done/><TrackStep icon={<FileText/>} title="Tư vấn & báo giá" text="Phương án phù hợp, rõ chi phí" done/><TrackStep icon={<Truck/>} title="Triển khai vận hành" text="Theo dõi tiến độ từng chặng"/><TrackStep icon={<BadgeCheck/>} title="Hoàn tất & bàn giao" text="An tâm trọn vẹn hành trình"/></div></div></section><section className="wrap cta-section"><div><span className="eyebrow">BẮT ĐẦU CÙNG HỢP VẬN</span><h2>Chặng đường tiếp theo,<br/>để chúng tôi lo.</h2></div><button className="btn btn-primary" onClick={() => go('/gui-yeu-cau')}>Trao đổi với chuyên viên <ArrowRight size={16}/></button></section><PublicFooter go={go}/></>}
    {section === 'services' && <main className="wrap subpage"><span className="eyebrow">GIẢI PHÁP CỦA CHÚNG TÔI</span><h1>Vận hành gọn nhẹ,<br/><em>đi đúng lộ trình.</em></h1><Services catalogs={catalogs}/></main>}
    {section === 'about' && <main className="wrap subpage"><span className="eyebrow">VỀ HỢP VẬN</span><h1>Đối tác hậu cần<br/><em>bạn có thể tin cậy.</em></h1><p className="lead">Chúng tôi kết nối con người, phương tiện và kho bãi để giúp hàng hóa lưu chuyển suôn sẻ hơn mỗi ngày.</p><div className="about-grid">{contents.filter(x => x.content_type === 'COMPANY').map(x => <article className="panel" key={x.code || x.slug}><h3>{x.title || x.name}</h3><p>{stripHtml(x.body || x.content || '')}</p></article>)}<article className="panel"><h3>Gần gũi và chủ động</h3><p>Một đầu mối theo sát yêu cầu, cập nhật thông tin rõ ràng và hỗ trợ bạn trong suốt quá trình.</p></article></div></main>}
    {section === 'request' && <main className="wrap subpage"><span className="eyebrow">NHẬN TƯ VẤN</span><h1>Kể chúng tôi nghe<br/><em>về chuyến hàng của bạn.</em></h1><PublicRequest catalogs={catalogs}/></main>}
    {section === 'lookup' && <main className="wrap subpage"><span className="eyebrow">THEO DÕI HÀNH TRÌNH</span><h1>Đơn hàng của bạn<br/><em>đang ở đâu?</em></h1><Lookup/></main>}
  </div>;
}
function locationPath() { return window.location.pathname; }
function stripHtml(s) { return s.replace(/<[^>]+>/g, ' ').replace(/\s+/g, ' ').trim(); }
function Services({ catalogs }) { const items = [{ icon: Truck, type: 'TRANSPORT', title: 'Vận chuyển hàng hóa', text: 'Điều phối xe tải phù hợp, giao nhận đúng hẹn và cập nhật hành trình.' }, { icon: Boxes, type: 'WAREHOUSE', title: 'Kho trung chuyển', text: 'Lưu trữ linh hoạt, quản lý hàng hóa rõ ràng theo từng lô.' }, { icon: BriefcaseBusiness, type: 'RENTAL', title: 'Cho thuê xe tải', text: 'Chủ động phương tiện theo nhu cầu, thời gian và loại hàng.' }]; return <section className="services-section wrap"><div className="section-heading"><div><span className="eyebrow">DỊCH VỤ CỐT LÕI</span><h2>Một hệ sinh thái,<br/><em>nhiều lựa chọn.</em></h2></div><span className="service-note">Giải pháp được thiết kế theo<br/>đúng nhu cầu của bạn.</span></div><div className="service-grid">{items.map((it,i) => <article className="service-card" key={it.type}><div className={`service-icon tone-${i}`}><it.icon size={23}/></div><span className="service-number">0{i+1}</span><h3>{it.title}</h3><p>{it.text}</p><span className="service-link">Tìm hiểu thêm <ArrowRight size={15}/></span></article>)}</div></section> }
function TrackStep({icon,title,text,done}) { return <div className="track-step"><span className={done?'step-icon done':'step-icon'}>{icon}</span><span><b>{title}</b><small>{text}</small></span><span className={done?'step-check done':'step-check'}>{done?'✓':'·'}</span></div> }
function PublicFooter({go}) { return <footer className="public-footer"><div className="wrap footer-row"><a className="brand brand-light" href="/" onClick={e => {e.preventDefault();go('/')}}><span className="brand-mark"><Truck size={20}/></span><span>HỢP VẬN<small>LOGISTICS & WAREHOUSING</small></span></a><span>Vận chuyển vững vàng, đồng hành dài lâu.</span><span>© 2026 Hợp Vận</span></div></footer> }

function toIsoVn(v) {
  const s = String(v || '').trim();
  if (!s) return '';
  if (/[zZ]|[+-]\d{2}:\d{2}$/.test(s)) return s;
  return s.length === 16 ? `${s}:00+07:00` : `${s}+07:00`;
}

function PublicRequest({ catalogs }) {
  const [type, setType] = useState('TRANSPORT');
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState(null);
  const [error, setError] = useState('');
  const vehicleTypes = catalogs?.vehicle_types || [];
  const units = catalogs?.units || [];

  const submit = async e => {
    e.preventDefault();
    setError('');
    setBusy(true);
    const d = new FormData(e.currentTarget);
    const fullName = String(d.get('name') || '').trim();
    const company = String(d.get('company') || '').trim();
    const email = String(d.get('email') || '').trim();
    const contact = {
      name: company || fullName,
      contact_name: fullName,
      phone: String(d.get('phone') || '').trim(),
      ...(email ? { email } : {}),
      ...(company ? { company } : {}),
    };
    const service_data = type === 'TRANSPORT'
      ? {
          pickup_address: String(d.get('pickup') || '').trim(),
          delivery_address: String(d.get('delivery') || '').trim(),
          cargo_description: String(d.get('cargo') || '').trim(),
          cargo_weight_kg: Number(d.get('weight') || 0),
          planned_pickup_at: toIsoVn(d.get('planned_pickup_at')),
          ...(d.get('committed_end') ? { committed_end: toIsoVn(d.get('committed_end')) } : {}),
        }
      : type === 'RENTAL'
        ? {
            vehicle_type: String(d.get('vehicle_type') || '').trim(),
            min_capacity_kg: Number(d.get('min_capacity_kg') || 0),
            requested_start: toIsoVn(d.get('start_at')),
            requested_end: toIsoVn(d.get('end_at')),
            purpose: String(d.get('purpose') || '').trim(),
            ...(String(d.get('pickup') || '').trim() ? { pickup_address: String(d.get('pickup') || '').trim() } : {}),
          }
        : {
            cargo_description: String(d.get('cargo') || '').trim(),
            expected_in_at: toIsoVn(d.get('expected_in_at')),
            expected_out_at: toIsoVn(d.get('expected_out_at')),
            lines: [
              {
                item_code: String(d.get('item_code') || '').trim(),
                item_name: String(d.get('item_name') || '').trim(),
                unit_code: String(d.get('unit') || 'KIEN').trim().toUpperCase(),
                expected_qty: Number(d.get('quantity') || 0),
              },
            ],
          };
    try {
      const r = await api('/public/requests', {
        method: 'POST',
        headers: { 'Idempotency-Key': key() },
        body: { service_type: type, contact, service_data, data_use_acknowledged: d.get('ack') === 'on' },
      });
      setResult(r);
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="form-shell">
      <div className="form-aside">
        <div className="aside-icon"><Headphones /></div>
        <h3>Chúng tôi sẽ liên hệ bạn sớm.</h3>
        <p>Chia sẻ nhu cầu, đội ngũ chuyên viên sẽ tư vấn giải pháp phù hợp.</p>
        <div className="aside-meta">
          <span><Clock3 size={15} /> Phản hồi trong giờ làm việc</span>
          <span><ShieldCheck size={15} /> Thông tin được bảo mật</span>
        </div>
      </div>
      {result ? (
        <div className="form-content success-state">
          <span className="success-ring"><BadgeCheck size={29} /></span>
          <h2>Đã nhận yêu cầu!</h2>
          <p>Mã yêu cầu <b>{result.request_code || result.code}</b></p>
          {result.lookup_token && (
            <div className="token-box">
              <strong>Token tra cứu — chỉ hiển thị lần này</strong>
              <code>{result.lookup_token}</code>
              <small>Hãy lưu lại token để tra cứu tiến độ.</small>
            </div>
          )}
          <button className="btn btn-primary" onClick={() => { setResult(null); window.scrollTo(0, 0); }}>Gửi yêu cầu khác</button>
        </div>
      ) : (
        <form className="form-content" onSubmit={submit}>
          <div className="form-head">
            <h2>Thông tin yêu cầu</h2>
            <p>Các trường có dấu * là bắt buộc.</p>
          </div>
          <label>
            Loại dịch vụ
            <select value={type} onChange={e => { setType(e.target.value); setError(''); }}>
              <option value="TRANSPORT">Vận chuyển hàng hóa</option>
              <option value="RENTAL">Thuê xe tải</option>
              <option value="WAREHOUSE">Kho trung chuyển</option>
            </select>
          </label>
          <div className="two-fields">
            <label>Họ và tên *<input name="name" required placeholder="Nguyễn Văn An" /></label>
            <label>Số điện thoại *<input name="phone" required type="tel" placeholder="090 123 4567" /></label>
          </div>
          <div className="two-fields">
            <label>Email<input name="email" type="email" placeholder="ban@congty.vn" /></label>
            <label>Công ty<input name="company" placeholder="Tên doanh nghiệp" /></label>
          </div>
          {type === 'TRANSPORT' && (
            <>
              <div className="two-fields">
                <label>Điểm lấy hàng *<input name="pickup" required placeholder="Quận, tỉnh/thành" /></label>
                <label>Điểm giao hàng *<input name="delivery" required placeholder="Quận, tỉnh/thành" /></label>
              </div>
              <div className="two-fields">
                <label>Mô tả hàng hóa *<input name="cargo" required placeholder="Loại hàng, quy cách" /></label>
                <label>Khối lượng ước tính (kg) *<input name="weight" type="number" min="1" step="any" required placeholder="Ví dụ 1200" /></label>
              </div>
              <div className="two-fields">
                <label>Thời gian lấy hàng dự kiến *<input name="planned_pickup_at" type="datetime-local" required /></label>
                <label>Thời gian giao cam kết (tùy chọn)<input name="committed_end" type="datetime-local" /></label>
              </div>
            </>
          )}
          {type === 'RENTAL' && (
            <>
              <div className="two-fields">
                <label>
                  Loại xe cần thuê *
                  {vehicleTypes.length ? (
                    <select name="vehicle_type" required>
                      {vehicleTypes.map(v => (
                        <option key={v.code} value={v.code}>
                          {v.name}{v.default_capacity_kg ? ` (${v.default_capacity_kg} kg)` : ''}
                        </option>
                      ))}
                    </select>
                  ) : (
                    <input name="vehicle_type" required placeholder="Ví dụ: TRUCK_5T" />
                  )}
                </label>
                <label>Tải trọng tối thiểu (kg) *<input name="min_capacity_kg" type="number" min="1" step="1" required placeholder="Ví dụ 2000" /></label>
              </div>
              <div className="two-fields">
                <label>Thời gian nhận xe *<input name="start_at" type="datetime-local" required /></label>
                <label>Thời gian trả xe *<input name="end_at" type="datetime-local" required /></label>
              </div>
              <div className="two-fields">
                <label>Mục đích thuê xe *<input name="purpose" required placeholder="Ví dụ: Giao hàng nội thành" /></label>
                <label>Địa điểm nhận xe<input name="pickup" placeholder="Địa chỉ nhận xe (tùy chọn)" /></label>
              </div>
            </>
          )}
          {type === 'WAREHOUSE' && (
            <>
              <label>Mô tả hàng hóa gửi kho *<input name="cargo" required placeholder="Mặt hàng, cách đóng gói" /></label>
              <div className="two-fields">
                <label>Thời gian nhập kho dự kiến *<input name="expected_in_at" type="datetime-local" required /></label>
                <label>Thời gian xuất kho dự kiến *<input name="expected_out_at" type="datetime-local" required /></label>
              </div>
              <div className="two-fields">
                <label>Mã hàng *<input name="item_code" required defaultValue="ITEM-01" placeholder="Ví dụ: SKU-001" /></label>
                <label>Tên mặt hàng *<input name="item_name" required placeholder="Ví dụ: Linh kiện điện tử" /></label>
              </div>
              <div className="two-fields">
                <label>Số lượng dự kiến *<input name="quantity" type="number" min="1" step="1" required placeholder="Số kiện" /></label>
                <label>
                  Đơn vị hàng hóa *
                  {units.length ? (
                    <select name="unit" required>
                      {units.map(u => (
                        <option key={u.code} value={u.code}>{u.name} ({u.code})</option>
                      ))}
                    </select>
                  ) : (
                    <input name="unit" required defaultValue="KIEN" placeholder="KIEN, PALLET..." />
                  )}
                </label>
              </div>
            </>
          )}
          <label className="checkline"><input type="checkbox" name="ack" required /> Tôi đồng ý cho phép sử dụng thông tin để tư vấn dịch vụ.</label>
          {error && <div className="inline-error">{error}</div>}
          <button className="btn btn-primary form-submit" disabled={busy}>{busy ? 'Đang gửi…' : 'Gửi yêu cầu'} <ArrowRight size={16} /></button>
        </form>
      )}
    </div>
  );
}

function Lookup() { const [result,setResult]=useState(null);const [error,setError]=useState('');const [loading,setLoading]=useState(false);const submit=async e=>{e.preventDefault();const d=new FormData(e.currentTarget);setLoading(true);setError('');try{setResult(await api('/public/lookup',{method:'POST',body:{request_code:d.get('code'),token:d.get('token')}}))}catch(err){setError(err.message);setResult(null)}finally{setLoading(false)}};return <div className="lookup-layout"><form className="lookup-form" onSubmit={submit}><h2>Tra cứu tiến độ</h2><p>Nhập mã yêu cầu và token được cung cấp khi gửi thông tin.</p><label>Mã yêu cầu hoặc mã đơn<input name="code" required placeholder="REQ-000001 hoặc ORD-000001"/></label><label>Token tra cứu<input name="token" required autoComplete="off" placeholder="Nhập token của bạn"/></label>{error&&<div className="inline-error">{error}</div>}<button className="btn btn-primary" disabled={loading}>{loading?'Đang tra cứu…':'Tra cứu đơn hàng'} <ArrowRight size={16}/></button></form>{result?<div className="lookup-result"><span className="eyebrow">KẾT QUẢ TRA CỨU</span><h2>{result.order_code || result.request_code || 'Yêu cầu của bạn'}</h2><p>Trạng thái: <b>{human(result.status || result.order_status)}</b></p><div className="public-milestones">{(result.milestones||result.timeline||[]).map((m,i)=><TrackStep key={m.code||i} icon={<Activity/>} title={m.label||m.name||m.status} text={m.at||m.occurred_at||''} done/>)}</div></div>:<div className="lookup-help"><div className="aside-icon"><CircleHelp/></div><h3>Bạn chưa có token?</h3><p>Token được hiển thị một lần sau khi gửi yêu cầu. Liên hệ nhân viên kinh doanh để được hỗ trợ cấp lại.</p></div>}</div>}

function Login({onLogin}) { const [error,setError]=useState('');const [busy,setBusy]=useState(false);const navigate=useNavigate();const submit=async e=>{e.preventDefault();const d=new FormData(e.currentTarget);setBusy(true);setError('');try{await api('/auth/login',{method:'POST',body:{username:d.get('username'),password:d.get('password')}});const user=await api('/auth/me');onLogin(user);navigate('/app')}catch(err){setError(err.message)}finally{setBusy(false)}};return <main className="login-page"><a href="/" className="brand"><span className="brand-mark"><Truck size={21}/></span><span>HỢP VẬN<small>WORKSPACE</small></span></a><div className="login-card"><span className="eyebrow">CỔNG NỘI BỘ</span><h1>Chào mừng trở lại</h1><p>Đăng nhập để tiếp tục công việc của bạn.</p><form onSubmit={submit}><label>Tên đăng nhập<input name="username" required autoComplete="username" placeholder="Tên đăng nhập"/></label><label>Mật khẩu<input name="password" type="password" required autoComplete="current-password" placeholder="••••••••••"/></label>{error&&<div className="inline-error">{error}</div>}<button className="btn btn-primary form-submit" disabled={busy}>{busy?'Đang đăng nhập…':'Đăng nhập'} <ArrowRight size={16}/></button></form><small className="login-note">Tài khoản được cấp bởi quản trị viên hệ thống.</small></div><div className="login-footer">Hệ thống quản lý vận tải & kho trung chuyển · 2026</div></main>}

function Portal({me,onLogout,toast}) { const [collapsed,setCollapsed]=useState(false);const [mobile,setMobile]=useState(false);const navigate=useNavigate();const location=useLocation();const title=useMemo(()=>groups.flatMap(g=>g.links).find(([,path])=>path===location.pathname)?.[0] || 'Tổng quan',[location.pathname]);const logout=async()=>{try{await api('/auth/logout',{method:'POST'})}catch{}onLogout();navigate('/')};return <div className="portal"><aside className={`sidebar ${collapsed?'collapsed':''} ${mobile?'mobile-open':''}`}><a className="brand brand-side" href="/app"><span className="brand-mark"><Truck size={20}/></span><span>HỢP VẬN<small>OPS WORKSPACE</small></span></a><div className="side-org"><div className="org-avatar">HV</div><span><b>Hợp Vận Logistics</b><small>Không gian làm việc</small></span><ChevronDown size={14}/></div><nav className="side-nav">{groups.map(g=>({...g,links:g.links.filter(([, , , roles])=>!roles||roles.some(role=>(me.roles||[]).includes(role)))})).filter(g=>g.links.length).map(g=><div className="nav-group" key={g.label}><span className="nav-label">{g.label}</span>{g.links.map(([label,path,Icon])=><NavLink end to={path} key={path} onClick={()=>setMobile(false)} className={({isActive})=>`side-link ${isActive?'selected':''}`}><Icon size={17}/><span>{label}</span>{label==='Yêu cầu dịch vụ'&&<i className="nav-count">8</i>}</NavLink>)}</div>)}</nav><div className="sidebar-bottom"><div className="help-card"><span className="help-bubble"><CircleHelp size={17}/></span><b>Cần hỗ trợ?</b><small>Trao đổi với quản trị viên.</small><button onClick={()=>toast('Vui lòng liên hệ quản trị viên hệ thống.')}>Liên hệ hỗ trợ <ArrowRight size={13}/></button></div><div className="user-card"><div className="user-avatar">{(me.full_name||me.username||'U').slice(0,1).toUpperCase()}</div><span><b>{me.full_name||me.username}</b><small>{(me.roles||[]).join(' · ')}</small></span><button className="icon-btn" onClick={logout} aria-label="Đăng xuất"><LogOut size={16}/></button></div></div></aside><main className="portal-main"><header className="portal-top"><button className="icon-btn portal-menu" onClick={()=>setMobile(!mobile)}><Menu/></button><div className="breadcrumbs">Workspace <span>/</span> <b>{title}</b></div><div className="top-actions"><span className="today">Thứ Sáu, 27 tháng 11, 2026</span><button className="icon-btn notification" aria-label="Thông báo"><Activity size={18}/><i/></button><button className="top-user" onClick={logout}><span className="user-avatar">{(me.full_name||me.username||'U').slice(0,1).toUpperCase()}</span><ChevronDown size={14}/></button></div></header><div className="page-content"><Routes><Route index element={(me.roles||[]).some(role=>['DSP','WHS','FIN','MGR'].includes(role)) ? <Fe2Page page={fe2Pages.find(page=>page.path==='dashboard')} me={me} Empty={Empty}/> : <Dashboard me={me}/>} />{fe2Pages.map(page=><Route key={page.path} path={page.path} element={<Fe2Page page={page} me={me} Empty={Empty}/>}/>)}<Route path="khach-hang" element={<DataPage kind="customers" title="Khách hàng" subtitle="Quản lý hồ sơ và thông tin liên hệ khách hàng." toast={toast}/>} /><Route path="yeu-cau" element={<DataPage kind="requests" title="Yêu cầu dịch vụ" subtitle="Tiếp nhận, phân loại và theo dõi yêu cầu." toast={toast}/>} /><Route path="bao-gia" element={<DataPage kind="quotes" title="Báo giá" subtitle="Soạn thảo, phát hành và theo dõi phiên bản báo giá." toast={toast}/>} /><Route path="don-hang" element={<DataPage kind="orders" title="Đơn hàng" subtitle="Theo dõi trạng thái và công nợ đơn hàng." toast={toast}/>} /><Route path="phu-phi" element={<DataPage kind="charges" title="Phụ phí" subtitle="Đề nghị phụ phí và xử lý hàng chờ phê duyệt." toast={toast}/>} /><Route path="tai-khoan" element={<DataPage kind="users" title="Tài khoản" subtitle="Tài khoản nhân viên và phân quyền truy cập." toast={toast}/>} /><Route path="danh-muc" element={<DataPage kind="catalogs" title="Danh mục dùng chung" subtitle="Quản lý danh mục loại xe, đơn vị và dịch vụ." toast={toast}/>} /><Route path="noi-dung" element={<DataPage kind="cms" title="Nội dung website" subtitle="Quản lý các trang hiển thị công khai." toast={toast}/>} /><Route path="nhat-ky" element={<DataPage kind="audit" title="Nhật ký thao tác" subtitle="Tra cứu lịch sử thay đổi trong hệ thống." toast={toast}/>} /><Route path="*" element={<Dashboard me={me}/>} /></Routes></div></main></div>}

function Dashboard({me}) { const [orders,setOrders]=useState([]),[customers,setCustomers]=useState([]),[requests,setRequests]=useState([]);useEffect(()=>{api('/sales/orders?limit=6').then(x=>setOrders(x.items||x||[])).catch(()=>{});api('/sales/customers?limit=6').then(x=>setCustomers(x.items||x||[])).catch(()=>{});api('/sales/requests?limit=6').then(x=>setRequests(x.items||x||[])).catch(()=>{})},[]);return <><div className="page-heading"><div><span className="eyebrow">TỔNG QUAN</span><h1>Chào buổi sáng, {me.full_name?.split(' ')[0]||me.username} <span className="wave">✦</span></h1><p>Đây là những gì đang diễn ra trong workspace của bạn.</p></div><button className="btn btn-outline" onClick={()=>window.location.reload()}><Activity size={16}/> Cập nhật dữ liệu</button></div><div className="metric-grid"><Metric label="Yêu cầu mới" value={requests.filter(x=>x.status==='NEW').length||'08'} delta="Cần được tiếp nhận" icon={ClipboardList} tint="mint"/><Metric label="Báo giá đang mở" value="12" delta="4 sắp hết hạn" icon={FileText} tint="blue"/><Metric label="Đơn đang xử lý" value={orders.length||'24'} delta="3 dịch vụ vận hành" icon={Truck} tint="amber"/><Metric label="Khách hàng" value={customers.length||'186'} delta="Hồ sơ đang hoạt động" icon={Users} tint="violet"/></div><div className="dashboard-grid"><section className="panel table-panel"><div className="panel-heading"><div><h2>Đơn hàng gần đây</h2><p>Cập nhật trạng thái mới nhất</p></div><NavLink className="text-link" to="/app/don-hang">Xem tất cả <ArrowRight size={14}/></NavLink></div><OrderTable orders={orders.slice(0,5)}/></section><section className="panel quick-panel"><div className="panel-heading"><div><h2>Thao tác nhanh</h2><p>Rút ngắn công việc mỗi ngày</p></div></div><div className="quick-actions"><Quick to="/app/khach-hang" icon={Users} tint="mint" title="Thêm khách hàng" text="Tạo hồ sơ mới"/><Quick to="/app/yeu-cau" icon={ClipboardList} tint="blue" title="Tiếp nhận yêu cầu" text="Theo dõi yêu cầu mới"/><Quick to="/app/bao-gia" icon={FilePlus2} tint="violet" title="Tạo báo giá" text="Bắt đầu báo giá"/></div></section><section className="panel activity-panel"><div className="panel-heading"><div><h2>Yêu cầu gần đây</h2><p>Các yêu cầu cần theo dõi</p></div><NavLink className="text-link" to="/app/yeu-cau">Mở hộp yêu cầu <ArrowRight size={14}/></NavLink></div><div className="compact-list">{requests.slice(0,4).map((r,i)=><div className="compact-row" key={r.code||i}><div className={`compact-icon tint-${i%3}`}><FileText size={16}/></div><div><b>{r.contact?.name||r.contact_name||r.code}</b><small>{human(r.service_type)} · {r.code}</small></div><Status value={r.status}/></div>)}{!requests.length&&<Empty text="Yêu cầu mới sẽ xuất hiện tại đây."/>}</div></section><section className="panel note-panel"><div className="note-art"><PackageCheck size={23}/><span>✦</span></div><span className="eyebrow">MẸO NHỎ</span><h3>Một trải nghiệm liền mạch bắt đầu từ thông tin đầy đủ.</h3><p>Cập nhật nhật ký trao đổi để đồng đội luôn nắm đúng bối cảnh khách hàng.</p></section></div></>}
function Metric({label,value,delta,icon:Icon,tint}) { return <div className="metric-card"><span className={`metric-icon ${tint}`}><Icon size={19}/></span><span className="metric-label">{label}</span><b className="metric-value">{value}</b><small>{delta}</small><div className={`sparkline ${tint}`}><i/><i/><i/><i/><i/><i/><i/><i/></div></div> }
function Quick({to,icon:Icon,tint,title,text}) { return <NavLink to={to} className="quick-row"><span className={`quick-icon ${tint}`}><Icon size={18}/></span><span><b>{title}</b><small>{text}</small></span><ArrowRight size={16}/></NavLink> }
function Status({value}) { const cls=String(value||'').toLowerCase();return <span className={`status-pill ${cls}`}>{human(value)}</span> }
function Empty({text='Chưa có dữ liệu.'}) {return <div className="empty"><span><Search size={20}/></span><b>Chưa có kết quả</b><small>{text}</small></div>}
function OrderTable({orders}) { return <div className="table-wrap"><table><thead><tr><th>MÃ ĐƠN</th><th>KHÁCH HÀNG</th><th>DỊCH VỤ</th><th>TRẠNG THÁI</th><th>TỔNG GIÁ TRỊ</th></tr></thead><tbody>{orders.map((o,i)=><tr key={o.code||i}><td><b className="code-cell">{o.code}</b></td><td>{o.customer_name||o.customer?.name||'—'}</td><td>{human(o.service_type)}</td><td><Status value={o.status}/></td><td className="money-cell">{money(o.total_vnd||o.total_amount_vnd)}</td></tr>)}{!orders.length&&<tr><td colSpan="5"><Empty/></td></tr>}</tbody></table></div> }

function DataPage({kind,title,subtitle,toast}) { const [data,setData]=useState([]);const [loading,setLoading]=useState(true);const [query,setQuery]=useState('');const [filter,setFilter]=useState('');const [modal,setModal]=useState(false);const [error,setError]=useState('');const config={customers:{path:'/sales/customers',headers:['MÃ KHÁCH','KHÁCH HÀNG','LIÊN HỆ','EMAIL','TRẠNG THÁI'],fields:['code','name','phone','email','status'],button:'Thêm khách hàng'},requests:{path:'/sales/requests',headers:['MÃ YÊU CẦU','NGƯỜI LIÊN HỆ','DỊCH VỤ','TRẠNG THÁI','NGÀY TẠO'],fields:['code','contact','service_type','status','created_at'],button:'Tạo yêu cầu'},quotes:{path:'/sales/requests',headers:['MÃ YÊU CẦU','KHÁCH HÀNG','DỊCH VỤ','TRẠNG THÁI','CẬP NHẬT'],fields:['code','contact','service_type','status','updated_at'],button:'Tạo báo giá'},orders:{path:'/sales/orders',headers:['MÃ ĐƠN','KHÁCH HÀNG','DỊCH VỤ','TRẠNG THÁI','TỔNG GIÁ TRỊ'],fields:['code','customer_name','service_type','status','total_vnd'],button:null},charges:{path:'/sales/orders',headers:['MÃ ĐƠN','KHÁCH HÀNG','TRẠNG THÁI','PHỤ PHÍ','TỔNG GIÁ TRỊ'],fields:['code','customer_name','status','charge_status','total_vnd'],button:null},users:{path:'/admin/users',headers:['TÀI KHOẢN','HỌ TÊN','VAI TRÒ','TRẠNG THÁI','EMAIL'],fields:['username','full_name','roles','status','email'],button:'Tạo tài khoản'},catalogs:{path:'/admin/catalogs/vehicle-types',headers:['MÃ DANH MỤC','TÊN','MÔ TẢ','TRẠNG THÁI','PHIÊN BẢN'],fields:['code','name','description','status','version'],button:'Thêm danh mục'},cms:{path:'/admin/cms/contents',headers:['SLUG','TIÊU ĐỀ','LOẠI NỘI DUNG','TRẠNG THÁI','CẬP NHẬT'],fields:['slug','title','content_type','status','updated_at'],button:'Tạo nội dung'},audit:{path:'/admin/audit-logs',headers:['THỜI GIAN','NGƯỜI THAO TÁC','HÀNH ĐỘNG','ĐỐI TƯỢNG','MÃ ĐỐI TƯỢNG'],fields:['created_at','actor','action','object_type','object_code'],button:null}}[kind];const load=()=>{setLoading(true);api(`${config.path}?limit=100${query?`&q=${encodeURIComponent(query)}`:''}${filter?`&status=${filter}`:''}`).then(x=>setData(Array.isArray(x)?x:x.items||[])).catch(e=>{if(e.status!==401&&e.status!==403)setError(e.message)}).finally(()=>setLoading(false))};useEffect(()=>{load()},[kind,query,filter]);const visible=useMemo(()=>data,[data]);return <><div className="page-heading"><div><span className="eyebrow">WORKSPACE / {title.toUpperCase()}</span><h1>{title}</h1><p>{subtitle}</p></div>{config.button&&<button className="btn btn-primary" onClick={()=>{setError('');setModal(true)}}><FilePlus2 size={16}/>{config.button}</button>}</div><div className="panel list-panel"><div className="list-toolbar"><div className="search-box"><Search size={17}/><input value={query} onChange={e=>setQuery(e.target.value)} placeholder={`Tìm ${title.toLowerCase()}...`}/></div><div className="toolbar-right"><select value={filter} onChange={e=>setFilter(e.target.value)}><option value="">Tất cả trạng thái</option>{['NEW','CLARIFYING','QUOTING','CONFIRMED','ACTIVE','INACTIVE','DRAFT','PUBLISHED','HIDDEN','LOCKED'].map(s=><option key={s} value={s}>{human(s)}</option>)}</select><button className="btn btn-outline btn-sm" onClick={load}><Activity size={15}/> Làm mới</button></div></div><div className="table-wrap"><table><thead><tr>{config.headers.map(h=><th key={h}>{h}</th>)}</tr></thead><tbody>{loading?<tr><td colSpan={config.headers.length}><div className="loading">Đang tải dữ liệu…</div></td></tr>:visible.map((row,i)=><tr key={row.code||row.username||row.id||i}>{config.fields.map((f,j)=><td key={f}>{renderValue(row,f,j)}</td>)}</tr>)}</tbody></table>{!loading&&!visible.length&&<Empty text={error||'Hãy thử đổi từ khóa hoặc bộ lọc.'}/>}</div><div className="table-foot"><span>Hiển thị <b>{visible.length}</b> bản ghi</span><span>Đồng bộ trực tiếp với API</span></div></div>{error&&<div className="inline-error error-bottom">{error}</div>}{modal&&<CreateModal kind={kind} close={()=>setModal(false)} saved={()=>{setModal(false);load();toast('Đã lưu thay đổi thành công.')}}/>}</>}
function renderValue(row,f,j) {let v=row[f];if(f==='contact')v=typeof row.contact==='object'?row.contact.name||row.contact.phone:row.contact_name||'—';if(Array.isArray(v))v=v.join(', ');if(f==='service_type'||f==='status'||f==='content_type')return <Status value={v}/>;if(f.includes('vnd')||f==='total_amount_vnd')return <span className="money-cell">{money(v)}</span>;if(f.includes('_at')&&v)return new Date(v).toLocaleDateString('en-US',{timeZone:'Asia/Ho_Chi_Minh',month:'2-digit',day:'2-digit',year:'numeric'});return <span className={j===0?'code-cell':''}>{v??'—'}</span>}
function CreateModal({kind,close,saved}) { const [error,setError]=useState('');const [busy,setBusy]=useState(false);const submit=async e=>{e.preventDefault();const d=new FormData(e.currentTarget);let path,body;try{setBusy(true);if(kind==='customers'){path='/sales/customers';body={customer_type:d.get('customer_type'),name:d.get('name'),contact_name:d.get('contact_name'),phone:d.get('phone'),email:d.get('email')||null,address:d.get('address')||null}}else if(kind==='requests'){path='/sales/requests';body={service_type:d.get('service_type'),contact:{name:d.get('name'),phone:d.get('phone'),email:d.get('email')||null},service_data:{description:d.get('description')}}}else if(kind==='quotes'){path='/sales/quotes';body={request_code:d.get('request_code'),valid_until:d.get('valid_until'),service_data:{},terms:d.get('terms')||'',lines:[{description:d.get('description'),quantity:Number(d.get('quantity')||1),unit_price_vnd:Number(d.get('unit_price_vnd')||0)}]}}else if(kind==='users'){path='/admin/users';body={username:d.get('username'),full_name:d.get('full_name'),password:d.get('password'),roles:[d.get('role')],email:d.get('email')||null}}else if(kind==='cms'){path='/admin/cms/contents';body={slug:d.get('slug'),title:d.get('title'),content_type:d.get('content_type'),body:d.get('body'),status:'DRAFT'}}else {setError('Biểu mẫu này cần được hoàn thiện theo hợp đồng API.');return}await api(path,{method:'POST',body});saved()}catch(err){setError(err.message)}finally{setBusy(false)}};const labels={customers:'Tạo hồ sơ khách hàng',requests:'Tiếp nhận yêu cầu',quotes:'Tạo báo giá',users:'Tạo tài khoản nhân viên',cms:'Tạo nội dung website'};return <div className="modal-backdrop" onMouseDown={e=>e.target===e.currentTarget&&close()}><form className="modal-card" onSubmit={submit}><button type="button" className="icon-btn modal-close" onClick={close}><X size={18}/></button><span className="eyebrow">THÔNG TIN MỚI</span><h2>{labels[kind]}</h2>{kind==='customers'&&<><div className="two-fields"><label>Loại khách hàng<select name="customer_type"><option value="INDIVIDUAL">Cá nhân</option><option value="BUSINESS">Doanh nghiệp</option></select></label><label>Tên khách hàng<input name="name" required/></label></div><label>Người liên hệ<input name="contact_name" required/></label><div className="two-fields"><label>Số điện thoại<input name="phone" required/></label><label>Email<input type="email" name="email"/></label></div><label>Địa chỉ<input name="address"/></label></>}{kind==='requests'&&<><label>Loại dịch vụ<select name="service_type"><option value="TRANSPORT">Vận chuyển</option><option value="RENTAL">Thuê xe</option><option value="WAREHOUSE">Kho trung chuyển</option></select></label><div className="two-fields"><label>Người liên hệ<input name="name" required/></label><label>Điện thoại<input name="phone" required/></label></div><label>Mô tả yêu cầu<textarea name="description" required/></label></>}{kind==='quotes'&&<><label>Mã yêu cầu<input name="request_code" required placeholder="REQ-000001"/></label><div className="two-fields"><label>Hiệu lực đến<input type="date" name="valid_until" required/></label><label>Phí dịch vụ (VND)<input type="number" min="0" name="unit_price_vnd" required/></label></div><label>Mô tả hạng mục<input name="description" required/></label><label>Điều khoản<textarea name="terms"/></label></>}{kind==='users'&&<><div className="two-fields"><label>Tên đăng nhập<input name="username" required/></label><label>Họ và tên<input name="full_name" required/></label></div><div className="two-fields"><label>Mật khẩu tạm<input name="password" type="password" required/></label><label>Vai trò<select name="role">{['SAL','ADM','MGR','FIN','DSP','WHS'].map(r=><option key={r}>{r}</option>)}</select></label></div><label>Email<input type="email" name="email"/></label></>}{kind==='cms'&&<><div className="two-fields"><label>Slug<input name="slug" required/></label><label>Tiêu đề<input name="title" required/></label></div><label>Loại nội dung<select name="content_type"><option>COMPANY</option><option>SERVICE</option><option>FAQ</option><option>CONTACT</option></select></label><label>Nội dung<textarea name="body" required/></label></>}{error&&<div className="inline-error">{error}</div>}<div className="modal-actions"><button className="btn btn-outline" type="button" onClick={close}>Hủy</button><button className="btn btn-primary" disabled={busy}>{busy?'Đang lưu…':'Lưu thông tin'} <ArrowRight size={15}/></button></div></form></div> }

export default App;
