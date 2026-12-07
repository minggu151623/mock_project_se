import test from 'node:test';
import assert from 'node:assert/strict';
import { visibleGroups, recordPath, aiLink } from './navigation.js';
const paths = roles => visibleGroups({ roles }).flatMap(group => group.links.map(link => link[1]));
test('staff navigation grants admin screens only to ADM and audit readers', () => {
  for (const role of ['SAL','DSP','WHS','FIN']) {
    assert.ok(!paths([role]).includes('tai-khoan'));
    assert.ok(!paths([role]).includes('nhat-ky'));
  }
  assert.ok(paths(['ADM']).includes('tai-khoan'));
  assert.ok(paths(['MGR']).includes('nhat-ky'));
  assert.ok(!paths(['MGR']).includes('tai-khoan'));
});
test('warehouse and finance navigation respect backend read scopes', () => {
  assert.deepEqual(paths(['WHS']), ['kho','dashboard']);
  assert.ok(!paths(['DSP']).includes('phu-phi'));
  assert.ok(paths(['FIN']).includes('thanh-toan'));
  assert.ok(!paths(['FIN']).includes('yeu-cau'));
});
test('multi-role users get a union with no duplicate paths', () => {
  const union = paths(['SAL','DSP','ADM']);
  assert.equal(new Set(union).size, union.length);
  assert.ok(union.includes('tai-khoan') && union.includes('van-tai'));
});
test('record links open the corresponding existing detail route', () => {
  assert.equal(recordPath('TRP-000001'), '/app/van-tai?record=TRP-000001');
  assert.equal(recordPath('LOT-000007'), '/app/kho?lot=LOT-000007');
  const url = new URL(aiLink('waa01_request_completion','REQ-000030'));
  assert.equal(url.searchParams.get('record'), 'REQ-000030');
  assert.deepEqual([...url.searchParams.keys()], ['tool','record']);
});
