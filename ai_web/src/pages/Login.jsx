// Đăng nhập bằng tài khoản của cổng nội bộ. Core đặt cookie phiên; dịch vụ AI dùng lại phiên đó.
import { useState } from 'react';
import { core } from '../api.js';
import FallbackNotice from '../components/FallbackNotice.jsx';

export default function Login({ onLogin }) {
  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);

  const submit = async e => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await core.login(username, password);
      await onLogin();
    } catch (err) {
      setError(err);
    } finally {
      setBusy(false);
    }
  };

  return (
    <main className="login">
      <form className="card login-card" onSubmit={submit}>
        <div className="brand"><span className="brand-mark">AI</span>Trợ lý AI</div>
        <p className="muted">Dùng tài khoản của cổng nội bộ. Quyền của bạn giữ nguyên như trên hệ thống nghiệp vụ.</p>
        <label>Tên đăng nhập<input autoComplete="username" value={username} onChange={e => setUsername(e.target.value)} /></label>
        <label>Mật khẩu<input type="password" autoComplete="current-password" value={password}
                              onChange={e => setPassword(e.target.value)} /></label>
        <FallbackNotice error={error} />
        <button className="btn primary" disabled={busy || !username || !password}>Đăng nhập</button>
      </form>
    </main>
  );
}
