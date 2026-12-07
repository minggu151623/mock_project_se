export const roleNames = { SAL: 'Kinh doanh', DSP: 'Điều phối', WHS: 'Thủ kho', FIN: 'Tài chính', MGR: 'Quản lý', ADM: 'Quản trị hệ thống' };
export const hasRole = (me, roles) => roles.some(role => me.roles?.includes(role));
export const workGroups = [
  { id: 'sales', title: 'Kinh doanh', icon: 'briefcase', links: [
    ['Yêu cầu dịch vụ', 'yeu-cau', ['SAL', 'MGR']], ['Khách hàng', 'khach-hang', ['SAL', 'MGR']],
    ['Báo giá', 'bao-gia', ['SAL', 'MGR']], ['Đơn hàng', 'don-hang', ['SAL', 'FIN', 'MGR']],
  ] },
  { id: 'operations', title: 'Vận hành', icon: 'truck', links: [
    ['Vận tải', 'van-tai', ['DSP', 'SAL', 'MGR']], ['Thuê xe', 'thue-xe', ['DSP', 'SAL', 'MGR']],
    ['Kho trung chuyển', 'kho', ['WHS', 'DSP', 'SAL', 'MGR']],
  ] },
  { id: 'finance', title: 'Tài chính', icon: 'wallet', links: [
    ['Thanh toán & công nợ', 'thanh-toan', ['FIN', 'SAL', 'MGR']], ['Phụ phí', 'phu-phi', ['SAL', 'MGR']],
  ] },
  { id: 'reports', title: 'Báo cáo', icon: 'chart', links: [
    ['Chỉ số & xuất báo cáo', 'dashboard', ['DSP', 'WHS', 'FIN', 'SAL', 'MGR']],
  ] },
  { id: 'admin', title: 'Quản trị', icon: 'settings', links: [
    ['Tài khoản', 'tai-khoan', ['ADM']], ['Danh mục', 'danh-muc', ['ADM']], ['Nội dung website', 'noi-dung', ['ADM']], ['Nhật ký thao tác', 'nhat-ky', ['ADM', 'MGR']],
  ] },
];
export const visibleGroups = me => workGroups.map(group => ({ ...group, links: group.links.filter(([, , roles]) => hasRole(me, roles)) })).filter(group => group.links.length);
export const aiOrigin = () => import.meta.env?.VITE_AI_WORKSPACE_URL || 'http://localhost:5184';
export function aiLink(tool, record) {
  const url = new URL(aiOrigin());
  if (tool) url.searchParams.set('tool', tool);
  if (record) url.searchParams.set('record', record);
  return url.href;
}
export function recordPath(code = '') {
  const type = code.split('-')[0];
  if (type === 'TRP') return `/app/van-tai?record=${encodeURIComponent(code)}`;
  if (type === 'RNT') return `/app/thue-xe?record=${encodeURIComponent(code)}`;
  if (type === 'LOT') return `/app/kho?lot=${encodeURIComponent(code)}`;
  if (type === 'REQ') return `/app/yeu-cau?q=${encodeURIComponent(code)}`;
  return `/app/don-hang?q=${encodeURIComponent(code)}`;
}
