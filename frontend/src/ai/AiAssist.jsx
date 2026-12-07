import { createContext, useContext, useEffect, useRef, useState } from 'react';
import { useLocation, useNavigate } from 'react-router-dom';
import { ArrowRight, ArrowUpRight, Minus, RefreshCw, Sparkles, X } from 'lucide-react';
import { label } from '../fe2/operations';
import { aiLink } from '../staff/navigation';
import { actionScreen, aiApi, aiErrorText, aiMe, citationLabel, featureOn, recordKind, staleNotice } from './assist';
import './ai.css';

// Trợ lý theo hồ sơ (OKA-04) trong cổng nghiệp vụ: nút "Gợi ý" ở các màn mở một hộp nhỏ ở góc phải.
// Hộp chỉ đọc và gợi ý, không ghi gì vào hồ sơ; thao tác vẫn do người dùng bấm trên màn hình.
// AI tắt, lỗi hoặc vai trò không dùng được thì nút không hiện và màn hình làm việc như bình thường.
const AiContext = createContext(null);

export function AiAssistProvider({ me, children }) {
  const [profile, setProfile] = useState(undefined);
  const [target, setTarget] = useState(null);
  // Phiên bản/trạng thái mà màn hình đang hiện cho từng mã, để biết gợi ý đã cũ so với màn hình chưa.
  const [shown, setShown] = useState({});

  useEffect(() => {
    let active = true;
    setTarget(null);
    aiMe(me.username).then(value => { if (active) setProfile(value); }, () => { if (active) setProfile(null); });
    return () => { active = false; };
  }, [me.username]);

  const enabled = featureOn(profile, 'ai2_record_assistant');
  const value = {
    enabled,
    current: target?.code || null,
    // Mỗi lần bấm là một lần hỏi mới, kể cả bấm lại đúng hồ sơ đang mở.
    open: (code, version, status) => setTarget(old => ({ code, version, status, ask: (old?.ask || 0) + 1 })),
    seen: (code, view) => setShown(old => {
      const same = old[code] && view && old[code].version === view.version && old[code].status === view.status;
      if (same || (!view && !old[code])) return old;
      const next = { ...old };
      if (view) next[code] = view; else delete next[code];
      return next;
    }),
  };

  return <AiContext.Provider value={value}>
    {children}
    {enabled && target && <AiDock me={me} target={target} view={shown[target.code]} onClose={() => setTarget(null)}/>}
  </AiContext.Provider>;
}

// version: phiên bản hồ sơ đang hiện (màn chi tiết, danh sách có version); status: trạng thái đang hiện (bàn làm việc).
export function AiSuggestButton({ code, version, status, label: text = 'Gợi ý', className = 'ai-row-btn' }) {
  const ai = useContext(AiContext);
  const ok = Boolean(ai?.enabled && recordKind(code));
  const shownVersion = Number.isInteger(version) ? version : undefined;
  const shownStatus = status || undefined;
  useEffect(() => {
    if (!ok) return undefined;
    ai.seen(code, { version: shownVersion, status: shownStatus });
    return () => ai.seen(code, null);
  }, [ok, code, shownVersion, shownStatus]);
  if (!ok) return null;
  return <button type="button" className={className} aria-pressed={ai.current === code} aria-label={`${text} cho ${code}`}
    onClick={() => ai.open(code, shownVersion, shownStatus)}><Sparkles size={className === 'ai-row-btn' ? 12 : 15}/> {text}</button>;
}

function AiDock({ me, target, view, onClose }) {
  const { code, ask: askId } = target;
  const kind = recordKind(code);
  const [state, setState] = useState({});
  const [small, setSmall] = useState(false);
  const heading = useRef(null);
  const navigate = useNavigate();
  const location = useLocation();
  const screenView = view || { version: target.version, status: target.status };

  const ask = async () => {
    setState({ busy: true });
    try {
      // Gửi phiên bản màn hình đang hiện: hồ sơ đã đổi thì trợ lý báo tải lại thay vì dùng dữ liệu cũ.
      const expected = screenView.version;
      const body = { record_code: code, ...(Number.isInteger(expected) && expected > 0 ? { expected_version: expected } : {}) };
      setState({ data: await aiApi('/knowledge/context', { method: 'POST', body, user: me.username }) });
    } catch (error) {
      setState({ error });
    }
  };

  useEffect(() => { setSmall(false); heading.current?.focus(); ask(); }, [code, askId]);
  useEffect(() => {
    const onKey = event => { if (event.key === 'Escape') onClose(); };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [onClose]);

  const { data, error, busy } = state;
  const output = data?.result?.output || {};
  const notes = output.operational_notes || [];
  const stale = data && staleNotice({ shownVersion: screenView.version, shownStatus: screenView.status, live: data.record });
  const screen = actionScreen(code, me.roles || []);
  const here = Boolean(screen) && `${location.pathname}${location.search}` === screen.path;

  const goToActions = () => {
    if (!here) { navigate(screen.path); return; }
    const actions = document.querySelector('.ai-suggest-btn')?.closest('.ops-actions');
    if (!actions) return;
    actions.scrollIntoView({ block: 'center', behavior: 'smooth' });
    actions.classList.add('ai-flash');
    setSmall(true); // thu hộp lại để không che các nút thao tác
    setTimeout(() => actions.classList.remove('ai-flash'), 1600);
  };

  return <aside className={`ai-dock ${small ? 'is-small' : ''}`} role="dialog" aria-modal="false" aria-labelledby="ai-dock-title">
    <header className="ai-dock-head">
      <span className="ai-assist-icon"><Sparkles size={16}/></span>
      <h2 id="ai-dock-title" ref={heading} tabIndex={-1} title={`Gợi ý cho ${kind} ${code}`}>Gợi ý · {code}</h2>
      <button className="ai-dock-icon" onClick={() => setSmall(value => !value)} aria-label={small ? 'Mở rộng hộp gợi ý' : 'Thu nhỏ hộp gợi ý'} aria-expanded={!small}><Minus size={16}/></button>
      <button className="ai-dock-icon" onClick={onClose} aria-label="Đóng hộp gợi ý"><X size={16}/></button>
    </header>

    {!small && <div className="ai-dock-body" aria-live="polite" aria-busy={Boolean(busy)}>
      {busy && <p className="ai-dock-wait"><RefreshCw size={15} className="ai-spin"/> Trợ lý đang đọc hồ sơ…</p>}
      {error && <div className={`ai-assist-error ${error.isFallback ? 'is-warn' : ''}`} role="alert">{aiErrorText(error)}</div>}

      {data && <>
        {stale && <div className="ai-assist-error is-warn" role="alert">
          Màn hình đang hiện {stale.status ? `trạng thái "${label(stale.from)}"` : stale.from}, còn trợ lý vừa đọc {stale.status ? `"${label(stale.to)}"` : stale.to}. Bấm "Làm mới" của trang rồi "Hỏi lại" trước khi thao tác.
        </div>}
        {data.blocking_warnings?.length > 0 && <div className="ai-assist-warn"><strong>Cần lưu ý trước</strong><ul>{data.blocking_warnings.map((text, i) => <li key={i}>{text}</li>)}</ul></div>}
        <div className={stale ? 'ai-dock-dim' : undefined}>
          <h3>Bạn có thể làm <span className="ai-dock-note">theo quy tắc hệ thống</span></h3>
          {data.checklist?.length ? <ol className="ai-assist-steps">{data.checklist.map((item, i) => <li key={i} className={item.blocking ? 'is-blocking' : ''}>
            <strong>{item.step}</strong>{item.blocking && <span className="ai-assist-tag">Làm trước</span>}
            {item.detail && <small>{item.detail}</small>}
            {item.rule_ref && <small className="ai-rule">Căn cứ: <code>{item.rule_ref}</code></small>}
          </li>)}</ol>
            : <p className="ai-assist-muted">Vai trò của bạn không có bước nào ở trạng thái này.</p>}
          {data.checklist?.length > 0 && screen && !stale && <button className="ai-dock-go" onClick={goToActions}>
            {here ? 'Tới các nút thao tác trên màn này' : `Mở ${screen.name} để thao tác`} <ArrowRight size={14}/>
          </button>}
          {data.other_role_steps?.length > 0 && <><h3>Chờ người khác</h3><ul className="ai-assist-others">{data.other_role_steps.map((item, i) => <li key={i}>{item.step} <span className="ai-assist-roles">{item.allowed_roles.join(', ')}{item.rule_ref && ` · ${item.rule_ref}`}</span></li>)}</ul></>}
          <h3>Tóm tắt <span className="ai-dock-note">do AI viết, bạn kiểm tra lại</span></h3>
          <p className="ai-assist-summary">{output.guidance_summary || 'Chưa có tóm tắt.'}</p>
          {notes.length > 0 && <ul className="ai-assist-notes">{notes.map((text, i) => <li key={i}>{text}</li>)}</ul>}
          {data.citations?.length > 0 && <p className="ai-assist-sources"><span>Theo:</span> {data.citations.map(citationLabel).join('; ')}</p>}
        </div>
      </>}
    </div>}

    {!small && <footer className="ai-dock-foot">
      <button className="ai-dock-retry" onClick={ask} disabled={busy}><RefreshCw size={13}/> Hỏi lại</button>
      <a href={aiLink('ai2_record_assistant', code)} target="_blank" rel="noreferrer">Hỏi thêm trong trợ lý <ArrowUpRight size={13}/></a>
    </footer>}
  </aside>;
}
