import { useRef, useState } from 'react';
import { Activity, ArrowRight, CircleHelp } from 'lucide-react';
import { api, human } from '../api';
import { LookupAccess, SavedLookups } from './LookupAccess';

export default function Lookup() {
  const [code, setCode] = useState('');
  const [token, setToken] = useState('');
  const [result, setResult] = useState(null);
  const [access, setAccess] = useState(null);
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(false);
  const heading = useRef(null);
  const inFlight = useRef(false);
  const lookup = async entry => {
    if (inFlight.current) return;
    inFlight.current = true;
    setCode(entry.code); setToken(entry.token);
    setLoading(true); setError(''); setResult(null); setAccess(null);
    try {
      const data = await api('/public/lookup', { method: 'POST', body: { request_code: entry.code, token: entry.token } });
      setResult(data); setAccess(entry);
      requestAnimationFrame(() => heading.current?.focus());
    } catch (err) { setError(err.message); }
    finally { setLoading(false); inFlight.current = false; }
  };
  return <>
    <div className="lookup-layout">
      <form className="lookup-form" onSubmit={e => { e.preventDefault(); lookup({ code: code.trim().toUpperCase(), token: token.trim() }); }}>
        <h2>Tra cứu tiến độ</h2><p>Nhập mã yêu cầu và token được cung cấp khi gửi thông tin.</p>
        <label>Mã yêu cầu hoặc mã đơn<input name="code" value={code} onChange={e => setCode(e.target.value)} disabled={loading} required placeholder="REQ-000001 hoặc ORD-000001" /></label>
        <label>Token tra cứu<input name="token" type="password" value={token} onChange={e => setToken(e.target.value)} disabled={loading} required autoComplete="off" placeholder="Nhập token của bạn" /></label>
        {error && <div className="inline-error" role="alert">{error}</div>}
        <button className="btn btn-primary" disabled={loading}>{loading ? 'Đang tra cứu…' : 'Tra cứu đơn hàng'} <ArrowRight size={16} /></button>
      </form>
      {result ? <div className="lookup-result" aria-busy={loading}>
        <span className="eyebrow">KẾT QUẢ TRA CỨU</span>
        <h2 ref={heading} tabIndex={-1}>{result.order_code || result.request_code}</h2>
        <p>Trạng thái: <b>{human(result.order_status || result.request_status || result.status)}</b></p>
        <div className="public-milestones">{(result.milestones || result.timeline || []).map((m, i) => <div className="track-step" key={m.code || i}>
          <span className="step-icon done"><Activity /></span><span><b>{m.label || m.name || m.status}</b><small>{m.at || m.occurred_at || ''}</small></span><span className="step-check done">✓</span>
        </div>)}</div>
        {access && <LookupAccess code={access.code} token={access.token} />}
      </div> : <div className="lookup-help"><div className="aside-icon"><CircleHelp /></div><h3>Bạn chưa có token?</h3><p>Token được hiển thị một lần sau khi gửi yêu cầu. Liên hệ nhân viên kinh doanh để được hỗ trợ cấp lại.</p></div>}
    </div>
    <SavedLookups onLookup={lookup} busy={loading} />
  </>;
}
