// Thông báo khi AI lỗi hoặc bị tắt. Quy trình thủ công trên cổng nội bộ luôn dùng tiếp được (AI-NFR-02).
import { portalOrigin } from '../workspace/navigation';
const PORTAL = portalOrigin().replace(/\/app\/?$/, '') + '/app';

export default function FallbackNotice({ error }) {
  if (!error) return null;
  return (
    <div className={`notice ${error.isFallback ? 'notice-warn' : 'notice-error'}`} role="alert">
      <strong>{error.message}</strong>
      {error.isFallback && (
        <p>
          Bạn vẫn xử lý được hồ sơ như bình thường trên{' '}
          <a href={PORTAL} target="_blank" rel="noreferrer">cổng nội bộ</a>.
        </p>
      )}
      {error.code && <small className="muted">Mã lỗi: {error.code}</small>}
    </div>
  );
}
