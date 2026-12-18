// Execute the component's actual click handler with a controlled transport.
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
const source = readFileSync('src/lib/components/chat/Chat.svelte','utf8');
const start = source.indexOf('const sendQueuedMessageNow =');
const end = source.indexOf('\n\t};',start);
assert(start > 0 && end > start);
const calls = [];
const parent = { id:'r', model:'openclaw_gateway.default' };
const msg = { parentId:'r', meta:{status:'pending'} };
const history = { currentId:'r', messages:{r:parent,a:msg} };
const submittingQueueIds = new Set();
const stopResponse = () => calls.push('stop');
const toast = {error: () => calls.push('error')};
const steerPendingMessage = async (_token,chat,id) => {
  assert.equal(chat,'chat');
  assert.equal(id,'a');
  calls.push('steer');
  throw new Error('stale');
};
const $chatId = 'chat';
const getAccessToken = () => '';
const click = new Function('history','stopResponse','toast','steerPendingMessage','$chatId',
  'getAccessToken','submittingQueueIds',source.slice(source.indexOf('const queueParent ='),source.indexOf('// Messages the backend queued'))+source.slice(start,end+4)+';return sendQueuedMessageNow;')(
  history,stopResponse,toast,steerPendingMessage,$chatId,getAccessToken,submittingQueueIds);
await Promise.all([click('a'),click('a')]);
assert.deepEqual(calls,['steer','error']);
msg.files = [{}];
await click('a');
assert.deepEqual(calls,['steer','error','error']);
parent.model = 'unrelated';
await click('a');
assert.deepEqual(calls,['steer','error','error','stop']);
console.log('Steer, duplicate click, stale, files and stock Send now: OK');
