// Gọi core (/api) và dịch vụ AI (/ai) qua cùng origin. Lỗi luôn có dạng {error: {code, message, details}}.

export class ApiError extends Error {
  constructor(status, error) {
    super(error?.message || `Yêu cầu thất bại (${status})`);
    this.status = status;
    this.code = error?.code;
    this.details = error?.details || {};
  }

  // Lỗi AI có details.fallback = "MANUAL": người dùng vẫn làm tiếp được bằng tay.
  get isFallback() {
    return this.details?.fallback === 'MANUAL';
  }
}

// Cookie phiên dùng chung cho mọi tab. Tab này gửi kèm tên người đang hiển thị để dịch vụ AI từ chối
// (409 SESSION_USER_CHANGED) nếu tab khác đã đăng nhập người khác, thay vì chạy dưới tên người mới.
let expectedUser = null;
const sessionListeners = new Set();

export function setExpectedUser(username) {
  expectedUser = username || null;
}

// App đăng ký để kiểm tra lại người dùng khi phiên đổi hoặc hết hạn.
export function onSessionChanged(listener) {
  sessionListeners.add(listener);
  return () => sessionListeners.delete(listener);
}

function aiHeaders(path, checkUser) {
  return checkUser && expectedUser && path.startsWith('/ai') ? { 'X-AI-Expected-User': expectedUser } : {};
}

async function parse(path, response, notify) {
  const isJson = (response.headers.get('content-type') || '').includes('application/json');
  const data = isJson ? await response.json() : null;
  if (!response.ok) {
    const error = new ApiError(response.status, data?.error);
    if (notify && path.startsWith('/ai') && (error.code === 'SESSION_USER_CHANGED' || response.status === 401)) {
      sessionListeners.forEach(listener => listener(error));
    }
    throw error;
  }
  return data;
}

export async function request(path, { method = 'GET', body, headers = {}, checkUser = true } = {}) {
  const response = await fetch(path, {
    method,
    credentials: 'include',
    headers: { ...(body ? { 'Content-Type': 'application/json' } : {}), ...aiHeaders(path, checkUser), ...headers },
    body: body ? JSON.stringify(body) : undefined,
  });
  return parse(path, response, checkUser);
}

export async function upload(path, file) {
  const form = new FormData();
  form.append('file', file);
  const response = await fetch(path, {
    method: 'POST', credentials: 'include', headers: aiHeaders(path, true), body: form,
  });
  return parse(path, response, true);
}

export const core = {
  login: (username, password) => request('/api/auth/login', { method: 'POST', body: { username, password } }),
  logout: () => request('/api/auth/logout', { method: 'POST' }),
};

export const ai = {
  // Không gửi tên mong đợi: dùng để biết cookie hiện thuộc về ai.
  me: () => request('/ai/me', { checkUser: false }),
  feedback: (code, body) => request(`/ai/results/${code}/feedback`, { method: 'POST', body }),
  action: code => request(`/ai/pending-actions/${code}`),
  confirm: code => request(`/ai/pending-actions/${code}/confirm`, { method: 'POST' }),
  reject: code => request(`/ai/pending-actions/${code}/reject`, { method: 'POST' }),
  trace: code => request(`/ai/traces/${code}`),
  adminFeatures: () => request('/ai/admin/features'),
  usage: days => request(`/ai/admin/usage?days=${days}`),
  quality: days => request(`/ai/analytics/quality?days=${days}`),
  toggleFeature: (name, enabled, reason) =>
    request(`/ai/admin/features/${name}`, { method: 'PUT', body: { enabled, reason } }),
  demoSummary: requestCode => request('/ai/demo/request-summary', { method: 'POST', body: { request_code: requestCode } }),
  // AI5 – Section 5
  reconcileRun: () => request('/ai/waa/reconcile/run', { method: 'POST' }),
  reconcileIssues: status => request(`/ai/waa/reconcile/issues${status ? `?status=${status}` : ''}`),
  reconcileIssue: code => request(`/ai/waa/reconcile/issues/${code}`),
  reconcileClose: (code, body) => request(`/ai/waa/reconcile/issues/${code}/close`, { method: 'POST', body }),
  reconcileRuns: () => request('/ai/waa/reconcile/runs'),
  incidentAnalyze: body => request('/ai/waa/incidents/analyze', { method: 'POST', body }),
  requestComplete: body => request('/ai/waa/requests/complete', { method: 'POST', body }),
  complaintAnalyze: body => request('/ai/waa/complaints/analyze', { method: 'POST', body }),
  changeAnalyze: body => request('/ai/waa/changes/analyze', { method: 'POST', body }),
  analyzeIntake: body => request('/ai/intake/analyze', { method: 'POST', body }),
  reviewIntakeAction: (actionCode, body) => request(`/ai/intake/pending-actions/${actionCode}/review`, { method: 'PATCH', body }),
  reviewIntakeResult: (resultCode, body) => request(`/ai/intake/results/${resultCode}/review`, { method: 'PATCH', body }),
  // Section 2 (AI2 – Trợ lý tri thức nghiệp vụ)
  knowledgeQa: body => request('/ai/knowledge/qa', { method: 'POST', body }),
  knowledgeTemplates: body => request('/ai/knowledge/templates', { method: 'POST', body }),
  knowledgeContext: body => request('/ai/knowledge/context', { method: 'POST', body }),
  knowledgeCompare: body => request('/ai/knowledge/compare', { method: 'POST', body }),
  knowledgeDocuments: (includeNonActive = true) =>
    request(`/ai/knowledge/documents?include_non_active=${includeNonActive ? 'true' : 'false'}`),
  knowledgeIndex: () => request('/ai/knowledge/index'),
  knowledgeIndexBuild: body => request('/ai/knowledge/index/build', { method: 'POST', body }),
  knowledgeIndexActivate: body => request('/ai/knowledge/index/activate', { method: 'POST', body }),
  activateComponentVersion: (feature, kind, version, reason) =>
    request(`/ai/admin/features/${feature}/versions/${kind}/${version}/activate`, { method: 'POST', body: { reason } }),
  // AI6 – Section 6
  analyticsQuery: (question, start, end) => request('/ai/analytics/query', {
    method: 'POST', body: { question, start: start || null, end: end || null },
  }),
  morningBulletin: date => request(`/ai/analytics/bulletin${date ? `?date=${encodeURIComponent(date)}` : ''}`),
  generateMorningBulletin: filters => request('/ai/analytics/bulletin/run', { method: 'POST', body: filters }),
  updateBulletinItem: (date, code, body) =>
    request(`/ai/analytics/bulletin/${encodeURIComponent(date)}/items/${encodeURIComponent(code)}`,
      { method: 'PATCH', body }),
  // AI3 – Section 3: PDF/JPG/PNG xử lý trong dịch vụ AI, không ghi vào core.
  uploadDocument: file => upload('/ai/documents/upload', file),
  analyzeDocument: (body, idempotencyKey) => request('/ai/documents/analyze', {
    method: 'POST', body, headers: { 'Idempotency-Key': idempotencyKey },
  }),
  documentNotes: code => request(`/ai/documents/${code}/notes`),
  saveDocumentNote: (code, body) => request(`/ai/documents/${code}/notes`, { method: 'POST', body }),
  documentRuns: code => request(`/ai/documents/${code}/runs`),
  documentRun: code => request(`/ai/documents/runs/${encodeURIComponent(code)}`),
};
