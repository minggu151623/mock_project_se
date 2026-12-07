// Đường dẫn tới màn hình xử lý trên cổng nội bộ Stage 1. AI không thao tác thay người dùng.
import { portalOrigin } from '../workspace/navigation';
const PORTAL = portalOrigin();
const ORIGIN = PORTAL.replace(/\/app\/?$/, '');

export default function ScreenLink({ screen, children }) {
  if (!screen) return null;
  const query = screen.ref ? `?q=${encodeURIComponent(screen.ref)}` : '';
  return (
    <a href={`${ORIGIN}${screen.path}${query}`} target="_blank" rel="noreferrer">
      {children || `Mở màn hình ${screen.label}`}
    </a>
  );
}
