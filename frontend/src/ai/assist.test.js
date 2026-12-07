import test from 'node:test';
import assert from 'node:assert/strict';
import { AiError, actionScreen, aiApi, aiErrorText, aiHeaders, citationLabel, featureOn, inboxCounts, recordKind, staleNotice } from './assist.js';

const reply = (status, body) => async () => ({
  ok: status < 400, status,
  headers: { get: () => 'application/json' },
  json: async () => body,
});

test('record panel only appears for record codes the record assistant can read', () => {
  assert.equal(recordKind('TRP-000012'), 'chuyến');
  assert.equal(recordKind('ord-000001'), 'đơn hàng');
  assert.equal(recordKind('LOT-000007'), 'lô kho');
  assert.equal(recordKind('INC-000003'), null);
  assert.equal(recordKind('TRUCK_2T'), null);
  assert.equal(recordKind(undefined), null);
});

test('AI calls carry the displayed user so a switched session is refused', async () => {
  assert.deepEqual(aiHeaders('sal1', false), { 'X-AI-Expected-User': 'sal1' });
  assert.deepEqual(aiHeaders('', true), { 'Content-Type': 'application/json' });
  let seen;
  const fetcher = async (url, init) => { seen = { url, init }; return reply(200, { ok: true })(); };
  await aiApi('/knowledge/context', { method: 'POST', body: { record_code: 'TRP-000001' }, user: 'dsp1', fetcher });
  assert.equal(seen.url, '/ai/knowledge/context');
  assert.equal(seen.init.credentials, 'include');
  assert.equal(seen.init.headers['X-AI-Expected-User'], 'dsp1');
  assert.equal(JSON.parse(seen.init.body).record_code, 'TRP-000001');
});

test('AI errors keep code and fallback so the screen can explain what to do', async () => {
  await assert.rejects(
    aiApi('/knowledge/context', { fetcher: reply(503, { error: { code: 'AI_UNAVAILABLE', message: 'Trợ lý đang bận.', details: { fallback: 'MANUAL' } } }) }),
    error => error instanceof AiError && error.code === 'AI_UNAVAILABLE' && error.isFallback,
  );
  const stale = new AiError(409, { code: 'STALE_RECORD_VERSION', message: 'x' });
  assert.match(aiErrorText(stale), /Làm mới/);
  const manual = new AiError(503, { code: 'AI_UNAVAILABLE', message: 'Trợ lý đang bận.', details: { fallback: 'MANUAL' } });
  assert.match(aiErrorText(manual), /vẫn xử lý hồ sơ như bình thường/);
});

test('feature switch and role list decide whether AI is offered', () => {
  const profile = { features: [{ name: 'ai2_record_assistant', enabled: true }, { name: 'waa05_daily_reconcile', enabled: false }] };
  assert.ok(featureOn(profile, 'ai2_record_assistant'));
  assert.ok(!featureOn(profile, 'waa05_daily_reconcile'));
  assert.ok(!featureOn(null, 'ai2_record_assistant'));
});

test('inbox counts only proposals still waiting and open exceptions', () => {
  const pending = { items: [{ status: 'PENDING' }, { status: 'EXECUTED' }, { status: 'PENDING' }] };
  assert.deepEqual(inboxCounts(pending, { summary: { open: 3 } }), { proposals: 2, exceptions: 3 });
  assert.deepEqual(inboxCounts(null, { items: [{ status: 'OPEN' }, { status: 'DONE' }] }), { proposals: 0, exceptions: 1 });
});

test('sources read as document title, version and section', () => {
  assert.equal(citationLabel({ title: 'SOP Giao nhận', version: '2', section_title: 'Bước 3' }), 'SOP Giao nhận · bản 2 · Bước 3');
  assert.equal(citationLabel({ doc_code: 'POL-01' }), 'POL-01');
});

test('action link only points to a screen the role can open', () => {
  assert.deepEqual(actionScreen('TRP-000007', ['DSP']), { path: '/app/van-tai?record=TRP-000007', name: 'màn chuyến' });
  assert.equal(actionScreen('ORD-000006', ['FIN']).path, '/app/thanh-toan?order=ORD-000006');
  assert.equal(actionScreen('LOT-000001', ['FIN']), null);
  assert.equal(actionScreen('REQ-000030', ['DSP']), null);
  assert.equal(actionScreen('INC-000001', ['MGR']), null);
});

test('screen data older than the system is reported by version, else by status', () => {
  assert.deepEqual(staleNotice({ shownVersion: 2, live: { version: 3, status: 'ASSIGNED' } }), { from: 'phiên bản 2', to: 'phiên bản 3' });
  assert.equal(staleNotice({ shownVersion: 3, live: { version: 3 } }), null);
  assert.deepEqual(staleNotice({ shownStatus: 'ASSIGNED', live: { version: 4, status: 'PICKED_UP' } }), { from: 'ASSIGNED', to: 'PICKED_UP', status: true });
  assert.equal(staleNotice({ shownStatus: 'ASSIGNED', live: { status: 'ASSIGNED' } }), null);
  assert.equal(staleNotice({ live: null }), null);
});
