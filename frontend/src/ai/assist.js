// Gọi dịch vụ AI (/ai) từ cổng nghiệp vụ. Cùng origin với /api nên dùng chung cookie phiên của core.
// AI chỉ đọc và gợi ý; mọi thao tác nghiệp vụ vẫn do người dùng bấm trên màn hình (SRS AI 2.2).
const AI_ROOT = import.meta.env?.VITE_AI_API_BASE_URL || '/ai';

export class AiError extends Error {
  constructor(status, error) {
    super(error?.message || `Trợ lý không phản hồi (${status})`);
    this.status = status;
    this.code = error?.code;
    this.details = error?.details || {};
  }

  // AI lỗi hoặc bị tắt: người dùng làm tiếp bằng tay như bình thường (AI-NFR-02).
  get isFallback() {
    return this.details?.fallback === 'MANUAL';
  }
}

// Header cho dịch vụ AI: tên người đang hiển thị, để AI từ chối nếu tab khác đã đăng nhập người khác.
export function aiHeaders(username, hasBody) {
  return { ...(hasBody ? { 'Content-Type': 'application/json' } : {}), ...(username ? { 'X-AI-Expected-User': username } : {}) };
}

export async function aiApi(path, { method = 'GET', body, user, fetcher = globalThis.fetch } = {}) {
  const response = await fetcher(`${AI_ROOT}${path}`, {
    method, credentials: 'include', headers: aiHeaders(user, Boolean(body)),
    ...(body ? { body: JSON.stringify(body) } : {}),
  });
  const isJson = (response.headers.get('content-type') || '').includes('application/json');
  const data = isJson ? await response.json() : null;
  if (!response.ok) throw new AiError(response.status, data?.error);
  return data;
}

// /ai/me chỉ đọc danh sách tính năng, không gọi model. Lưu theo người dùng để đổi tài khoản thì đọc lại.
const meCache = new Map();
export function aiMe(username) {
  if (!meCache.has(username)) {
    const promise = aiApi('/me', { user: username }).catch(error => { meCache.delete(username); throw error; });
    meCache.set(username, promise);
  }
  return meCache.get(username);
}

export const featureOn = (profile, name) => Boolean(profile?.features?.some(item => item.name === name && item.enabled));

const RECORD_TYPES = { REQ: 'yêu cầu', ORD: 'đơn hàng', TRP: 'chuyến', RNT: 'hồ sơ thuê', LOT: 'lô kho' };
// Loại hồ sơ mà trợ lý theo hồ sơ (OKA-04) đọc được; mã khác thì không hiện khung gợi ý.
export function recordKind(code) {
  const match = /^([A-Z]{3})-\d{4,12}$/.exec(String(code || '').trim().toUpperCase());
  return match ? RECORD_TYPES[match[1]] || null : null;
}

export function citationLabel(source) {
  if (typeof source === 'string') return source;
  const title = source?.title || source?.doc_code || 'Tài liệu';
  return [title, source?.version && `bản ${source.version}`, source?.section_title].filter(Boolean).join(' · ');
}

// Lời báo lỗi dễ hiểu cho người dùng, kèm việc nên làm tiếp.
export function aiErrorText(error) {
  if (!error) return '';
  if (error.code === 'STALE_RECORD_VERSION') return 'Hồ sơ vừa được người khác cập nhật. Bấm "Làm mới" của trang rồi hỏi lại trợ lý.';
  if (error.code === 'SESSION_USER_CHANGED') return 'Trình duyệt đã đăng nhập tài khoản khác ở tab khác. Tải lại trang trước khi hỏi trợ lý.';
  if (error.isFallback) return `${error.message} Bạn vẫn xử lý hồ sơ như bình thường trên màn này.`;
  return error.message;
}

// Đếm việc AI đang chờ người dùng: đề xuất chờ xác nhận và ngoại lệ đối soát còn mở hôm nay.
export function inboxCounts(pending, issues) {
  const proposals = (pending?.items || []).filter(item => item.status === 'PENDING').length;
  const exceptions = issues?.summary?.open ?? (issues?.items || []).filter(item => item.status === 'OPEN').length;
  return { proposals, exceptions };
}

// Màn để thực hiện các bước của một hồ sơ (OKA-04: "liên kết thao tác mà người dùng có quyền").
// Trả null nếu vai trò không mở được màn đó, để không đưa người dùng tới trang bị chặn.
const ACTION_SCREENS = {
  TRP: { path: code => `/app/van-tai?record=${code}`, roles: ['DSP', 'SAL', 'MGR'], name: 'màn chuyến' },
  RNT: { path: code => `/app/thue-xe?record=${code}`, roles: ['DSP', 'SAL', 'MGR'], name: 'màn thuê xe' },
  LOT: { path: code => `/app/kho?lot=${code}`, roles: ['WHS', 'DSP', 'SAL', 'MGR'], name: 'màn lô kho' },
  ORD: { path: code => `/app/thanh-toan?order=${code}`, roles: ['FIN', 'SAL', 'MGR'], name: 'màn đơn hàng' },
  REQ: { path: code => `/app/yeu-cau?q=${code}`, roles: ['SAL', 'MGR'], name: 'màn yêu cầu' },
};
export function actionScreen(code, roles = []) {
  const value = String(code || '').trim().toUpperCase();
  const screen = recordKind(value) && ACTION_SCREENS[value.slice(0, 3)];
  if (!screen || !screen.roles.some(role => roles.includes(role))) return null;
  return { path: screen.path(encodeURIComponent(value)), name: screen.name };
}

// Màn hình đang hiện dữ liệu cũ hơn hệ thống? So phiên bản nếu có, không có thì so trạng thái.
export function staleNotice({ shownVersion, shownStatus, live }) {
  if (!live) return null;
  if (Number.isInteger(shownVersion) && Number.isInteger(live.version) && live.version !== shownVersion) {
    return { from: `phiên bản ${shownVersion}`, to: `phiên bản ${live.version}` };
  }
  if (shownStatus && live.status && shownStatus !== live.status) return { from: shownStatus, to: live.status, status: true };
  return null;
}
