export const LOOKUP_STORAGE_KEY = 'hopvan.saved-lookups.v1';

export function validEntry(entry) {
  return entry && typeof entry.code === 'string' && /^(REQ|ORD)-\d{6,}$/.test(entry.code) &&
    typeof entry.token === 'string' && /^[A-Za-z0-9_-]{20,256}$/.test(entry.token) &&
    typeof entry.savedAt === 'string' && Number.isFinite(Date.parse(entry.savedAt));
}

export function readLookups(storage) {
  const raw = storage.getItem(LOOKUP_STORAGE_KEY);
  if (!raw) return [];
  const entries = JSON.parse(raw);
  if (!Array.isArray(entries) || !entries.every(validEntry)) {
    throw new Error('INVALID_SAVED_LOOKUPS');
  }
  return entries;
}

export function saveLookup(storage, entry) {
  if (!validEntry(entry)) throw new Error('INVALID_LOOKUP');
  const entries = [{ code: entry.code, token: entry.token, savedAt: entry.savedAt },
    ...readLookups(storage).filter(item => item.code !== entry.code)];
  storage.setItem(LOOKUP_STORAGE_KEY, JSON.stringify(entries));
  return entries;
}

export function removeLookup(storage, code) {
  const entries = readLookups(storage).filter(item => item.code !== code);
  if (entries.length) storage.setItem(LOOKUP_STORAGE_KEY, JSON.stringify(entries));
  else storage.removeItem(LOOKUP_STORAGE_KEY);
  return entries;
}

export function lookupFileText({ code, token }) {
  return ['HỢP VẬN — THÔNG TIN TRA CỨU', `Mã hồ sơ: ${code}`, `Token tra cứu: ${token}`, '',
    'Mở website Hợp Vận, chọn Tra cứu đơn và nhập mã hồ sơ cùng token ở trên.',
    'Giữ riêng tệp này. Người có mã và token có thể xem tiến độ hồ sơ.',
    'Yêu cầu đã tiếp nhận chưa đồng nghĩa với chốt giá hoặc giữ xe.'].join('\n');
}
