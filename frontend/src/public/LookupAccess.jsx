import { useEffect, useState } from 'react';
import { readLookups, saveLookup, removeLookup, lookupFileText } from './lookupStorage';

const CHANGED = 'hopvan-lookups-changed';
export function useSavedLookups() {
  const [state, setState] = useState({ entries: [], error: '' });
  useEffect(() => {
    const refresh = () => {
      try { setState({ entries: readLookups(window.localStorage), error: '' }); }
      catch { setState({ entries: [], error: 'Không đọc được danh sách đã lưu. Bạn vẫn có thể nhập mã và token để tra cứu.' }); }
    };
    refresh();
    window.addEventListener('storage', refresh);
    window.addEventListener(CHANGED, refresh);
    return () => {
      window.removeEventListener('storage', refresh);
      window.removeEventListener(CHANGED, refresh);
    };
  }, []);
  return state;
}

function changed() { window.dispatchEvent(new Event(CHANGED)); }

export function LookupAccess({ code, token }) {
  const { entries } = useSavedLookups();
  const [notice, setNotice] = useState('');
  useEffect(() => setNotice(''), [code, token]);
  const saved = entries.some(item => item.code === code && item.token === token);
  const save = () => {
    try {
      saveLookup(window.localStorage, { code, token, savedAt: new Date().toISOString() });
      changed();
      setNotice('Đã lưu. Mở Tra cứu đơn để xem danh sách trên trình duyệt này.');
    } catch {
      setNotice('Không lưu được trên trình duyệt này. Hãy tải thông tin tra cứu về để giữ lại.');
    }
  };
  const download = () => {
    let url;
    try {
      url = URL.createObjectURL(new Blob(['\uFEFF', lookupFileText({ code, token })], { type: 'text/plain;charset=utf-8' }));
      const anchor = document.createElement('a');
      anchor.href = url;
      anchor.download = `HopVan-tra-cuu-${code}.txt`;
      document.body.appendChild(anchor);
      anchor.click();
      anchor.remove();
      setNotice('Đã yêu cầu tải tệp. Hãy kiểm tra mục tải xuống của trình duyệt.');
    } catch { setNotice('Không tải được tệp. Hãy sao chép mã và token đang hiển thị để giữ lại.'); }
    finally { if (url) setTimeout(() => URL.revokeObjectURL(url), 30000); }
  };
  return <div className="lookup-access">
    <p className="lookup-privacy">Thông tin đã lưu có chứa token. Chỉ lưu trên thiết bị cá nhân, tránh máy dùng chung. Dữ liệu ở trình duyệt này cho đến khi bạn xóa, không đồng bộ sang thiết bị khác.</p>
    <div className="lookup-actions">
      <button className="btn btn-outline" type="button" onClick={download}>Tải thông tin tra cứu</button>
      <button className="btn btn-primary" type="button" disabled={saved} onClick={save}>{saved ? 'Đã lưu trên thiết bị' : 'Lưu trên thiết bị này'}</button>
    </div>
    <p className="lookup-notice" role="status">{notice}</p>
  </div>;
}

export function SavedLookups({ onLookup, busy }) {
  const { entries, error } = useSavedLookups();
  const [notice, setNotice] = useState('');
  const remove = code => {
    try {
      removeLookup(window.localStorage, code);
      changed();
      setNotice(`Đã xóa ${code} khỏi thiết bị. Hồ sơ trên hệ thống vẫn được giữ nguyên.`);
    } catch { setNotice('Không xóa được thông tin đã lưu. Hãy kiểm tra quyền lưu trữ của trình duyệt.'); }
  };
  return <section className="saved-lookups" aria-labelledby="saved-lookups-title">
    <h2 id="saved-lookups-title">Yêu cầu đã lưu trên thiết bị này</h2>
    <p className="lookup-privacy">Chỉ hiển thị các hồ sơ bạn đã chọn lưu trong trình duyệt này. Xóa dữ liệu trình duyệt sẽ mất danh sách.</p>
    {error && <p role="alert" className="inline-error">{error}</p>}
    {!error && entries.length === 0 && <p>Bạn chưa lưu yêu cầu nào.</p>}
    <ul className="saved-lookup-list">{entries.map(entry => <li key={entry.code}>
      <div><strong>{entry.code}</strong><small>Lưu ngày {new Date(entry.savedAt).toLocaleDateString('vi-VN')}</small></div>
      <div className="lookup-actions">
        <button className="btn btn-outline" type="button" disabled={busy} aria-label={`Xem tiến độ ${entry.code}`} onClick={() => onLookup(entry)}>Xem tiến độ</button>
        <button className="btn btn-outline" type="button" aria-label={`Xóa ${entry.code} khỏi thiết bị`} onClick={() => remove(entry.code)}>Xóa khỏi thiết bị</button>
      </div>
    </li>)}</ul>
    <p role="status" className="lookup-notice">{notice}</p>
  </section>;
}
