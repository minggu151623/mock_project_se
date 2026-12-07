import test from 'node:test';
import assert from 'node:assert/strict';
import { availableGroups, toolGroups } from './navigation.js';
import { requestContext } from './recordContext.js';
test('only enabled authorized tools appear in workspace groups', () => {
  const me = { features: [{ name:'waa01_request_completion',enabled:true },{ name:'waa02_incident_assist',enabled:false }] };
  const groups = availableGroups(me, { waa01_request_completion:{}, waa02_incident_assist:{} });
  assert.equal(groups.length,1);
  assert.deepEqual(groups[0].tools, ['waa01_request_completion']);
});
test('every feature has one work group and groups remain compact', () => {
  const tools = toolGroups.flatMap(group => group.tools);
  assert.equal(new Set(tools).size, tools.length);
  assert.equal(tools.length,14);
  assert.ok(toolGroups.length <= 5);
});
test('request context uses verified API fields without copying private lookup access', () => {
  const context = requestContext({ code:'REQ-000030', service_type:'TRANSPORT', initial_contact:{name:'Khách mẫu', phone:'0900000000'}, public_token_hash:'not-for-the-UI', service_data:{ pickup_address:'Cảng',delivery_address:'Kho',cargo_weight_kg:1200 } });
  assert.equal(context.request_code,'REQ-000030');
  assert.equal(context.phone,'0900000000');
  assert.ok(context.message.includes('1200'));
  assert.ok(context.message.includes('Điểm lấy hàng: Cảng'));
  assert.ok(!JSON.stringify(context).includes('public_token'));
});
test('warehouse line details and zero values survive context handover', () => {
  const context = requestContext({code:'REQ-000002',service_type:'WAREHOUSE',service_data:{lines:[{item_code:'A',item_name:'Kiện',expected_qty:12,unit_code:'KIEN'}],cargo_weight_kg:0}});
  assert.ok(context.message.includes('12 KIEN'));
  assert.ok(context.message.includes('Khối lượng (kg): 0'));
});
