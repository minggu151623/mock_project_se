export const roleLabels = { SAL: 'Kinh doanh', DSP: 'Điều phối', WHS: 'Thủ kho', FIN: 'Tài chính', MGR: 'Quản lý', ADM: 'Quản trị hệ thống' };
export const toolGroups = [
  { id: 'requests', title: 'Yêu cầu & khách hàng', icon: 'briefcase', description: 'Tiếp nhận nhu cầu, hoàn thiện hồ sơ và chuẩn bị phản hồi cho khách.', tools: ['waa01_request_completion', 'ai1_customer_intake', 'waa03_complaint_triage', 'waa04_change_analysis', 'demo_request_summary'] },
  { id: 'operations', title: 'Vận hành & đối soát', icon: 'truck', description: 'Kiểm tra nghiệp vụ, xử lý tình huống và theo dõi ngoại lệ.', tools: ['waa05_daily_reconcile', 'waa02_incident_assist'] },
  { id: 'knowledge', title: 'Quy định & biểu mẫu', icon: 'book', description: 'Tra cứu tài liệu đang có hiệu lực và đối chiếu nguồn.', tools: ['ai2_knowledge_qa', 'ai2_template_finder', 'ai2_record_assistant', 'ai2_doc_compare'] },
  { id: 'documents', title: 'Chứng từ', icon: 'file', description: 'Trích thông tin và kiểm tra chứng từ trước khi sử dụng.', tools: ['ai3_document_processing'] },
  { id: 'reports', title: 'Phân tích & báo cáo', icon: 'chart', description: 'Hỏi số liệu, xem nguồn và kiểm tra các chỉ số điều hành.', tools: ['maa01_query', 'maa02_morning_bulletin'] },
];
export function availableGroups(me, pages) {
  const allowed = new Set(me.features.filter(feature => feature.enabled).map(feature => feature.name));
  return toolGroups.map(group => ({ ...group, tools: group.tools.filter(name => allowed.has(name) && pages[name]) })).filter(group => group.tools.length);
}
export const portalOrigin = () => import.meta.env?.VITE_CORE_PORTAL_URL || 'http://localhost:5174';
export function initialTool() { return new URL(window.location.href).searchParams.get('tool') || 'home'; }
export function openTool(name, record) {
  const url = new URL(window.location.href);
  url.searchParams.delete('record');
  if (name === 'home') url.searchParams.delete('tool');
  else url.searchParams.set('tool', name);
  if (record) url.searchParams.set('record', record);
  window.history.pushState({}, '', url);
  window.dispatchEvent(new PopStateEvent('popstate'));
}
export const toolTitles = {
  waa01_request_completion: 'Hoàn thiện hồ sơ', ai1_customer_intake: 'Phân tích lời khách', waa03_complaint_triage: 'Khiếu nại', waa04_change_analysis: 'Thay đổi đơn', demo_request_summary: 'Tóm tắt (mẫu)',
  waa05_daily_reconcile: 'Đối soát cuối ngày', waa02_incident_assist: 'Xử lý sự cố', ai2_knowledge_qa: 'Hỏi quy định', ai2_template_finder: 'Tìm biểu mẫu', ai2_record_assistant: 'Tra theo hồ sơ', ai2_doc_compare: 'So sánh phiên bản', ai3_document_processing: 'Xử lý chứng từ', maa01_query: 'Hỏi số liệu', maa02_morning_bulletin: 'Bản tin đầu ngày',
};
