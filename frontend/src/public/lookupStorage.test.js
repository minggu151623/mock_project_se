import test from 'node:test';
import assert from 'node:assert/strict';
import { readLookups, saveLookup, removeLookup, LOOKUP_STORAGE_KEY, lookupFileText } from './lookupStorage.js';

const entry = { code: 'REQ-000001', token: 'synthetic-test-token-only-001', savedAt: '2026-12-07T08:00:00Z' };
const memory = () => {
  const items = new Map();
  return { getItem: key => items.get(key) ?? null, setItem: (key, value) => items.set(key, value), removeItem: key => items.delete(key) };
};
test('saving keeps only lookup credentials, updates rotated token and survives reload', () => {
  const storage = memory();
  saveLookup(storage, { ...entry, phone: 'not-stored' });
  saveLookup(storage, { ...entry, token: 'synthetic-rotated-token-002' });
  assert.deepEqual(readLookups(storage), [{ ...entry, token: 'synthetic-rotated-token-002' }]);
  assert.ok(!storage.getItem(LOOKUP_STORAGE_KEY).includes('phone'));
});
test('removing one entry preserves the rest and removes the key after the last entry', () => {
  const storage = memory();
  saveLookup(storage, entry);
  saveLookup(storage, { ...entry, code: 'REQ-000002' });
  assert.deepEqual(removeLookup(storage, 'REQ-000002'), [entry]);
  removeLookup(storage, entry.code);
  assert.equal(storage.getItem(LOOKUP_STORAGE_KEY), null);
});
test('malformed storage is reported without overwriting existing data', () => {
  const storage = memory();
  storage.setItem(LOOKUP_STORAGE_KEY, '{broken');
  assert.throws(() => readLookups(storage));
  assert.throws(() => saveLookup(storage, entry));
  assert.equal(storage.getItem(LOOKUP_STORAGE_KEY), '{broken');
});
test('storage access and quota failures propagate to the UI', () => {
  assert.throws(() => readLookups({ getItem() { throw new Error('blocked'); } }));
  const storage = memory();
  storage.setItem = () => { throw new Error('quota'); };
  assert.throws(() => saveLookup(storage, entry));
});
test('invalid stored entries are rejected', () => {
  const storage = memory();
  storage.setItem(LOOKUP_STORAGE_KEY, JSON.stringify([{ ...entry, code: '<script>' }]));
  assert.throws(() => readLookups(storage));
  assert.throws(() => saveLookup(memory(), { ...entry, savedAt: 'invalid' }));
});
test('download includes the full credentials and Vietnamese instructions', () => {
  const text = lookupFileText(entry);
  assert.ok(text.includes(entry.code));
  assert.ok(text.includes(entry.token));
  assert.ok(text.includes('Giữ riêng tệp này'));
  assert.ok(!text.includes('?token='));
});
