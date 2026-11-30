import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import vm from 'node:vm';

const source = readFileSync(new URL('../public/push-sw.js', import.meta.url), 'utf8');
function worker({ userId = 2, muted = false, visible = false, networkError = false } = {}) {
  const handlers: Record<string, (event: unknown) => void> = {};
  const shown: { title: string; options: Record<string, unknown> }[] = [];
  const opened: string[] = [], messages: unknown[] = [];
  const client = { url: 'https://chat.example/', focus: async () => {}, postMessage: (message: { type: string }, ports?: MessagePort[]) => {
    messages.push(message);
    if (message.type === 'push.context') ports?.[0].postMessage({ userId, chatId: 1, visible });
  } };
  const self = {
    location: { origin: 'https://chat.example' }, addEventListener: (type: string, handler: (event: unknown) => void) => { handlers[type] = handler; },
    registration: { showNotification: async (title: string, options: Record<string, unknown>) => { shown.push({ title, options }); }, getNotifications: async () => [] },
    clients: { matchAll: async () => [client], openWindow: async (url: string) => { opened.push(url); }, claim: async () => {} }, skipWaiting: async () => {},
  };
  vm.runInNewContext(source, { self, MessageChannel, URL, setTimeout, clearTimeout, fetch: async (url: string) => {
    if (networkError) throw new Error('Offline');
    return Response.json(url.includes('muted-chats') ? { chat_ids: muted ? [1] : [] } : { id: userId });
  } });
  const dispatch = async (type: string, data: unknown) => {
    let job: Promise<void> | undefined;
    handlers[type]({ data: { json: () => data }, notification: { data, close() {} }, waitUntil: (promise: Promise<void>) => { job = promise; } });
    await job;
  };
  return { shown, opened, messages, dispatch };
}
const payload = { type: 'message.created', user_id: 2, chat_id: 1, message_id: 10 };

test('worker shows a generic grouped notification with no preview', async () => {
  const f = worker(); await f.dispatch('push', payload);
  assert.equal(f.shown.length, 1); assert.equal(f.shown[0].options.body, 'Новое сообщение');
  assert.equal(f.shown[0].options.tag, 'aws-message-2-1');
});
test('worker suppresses muted, visible, other-account and unverifiable notifications', async () => {
  for (const options of [{ muted: true }, { visible: true }, { userId: 3 }, { networkError: true }]) {
    const f = worker(options); await f.dispatch('push', payload); assert.equal(f.shown.length, 0);
  }
});
test('click opens matching chat in current app and never opens another account chat', async () => {
  const f = worker(); await f.dispatch('notificationclick', payload);
  assert.ok(f.messages.some(value => (value as { type: string }).type === 'push.open'));
  const other = worker({ userId: 3 }); await other.dispatch('notificationclick', payload);
  assert.equal(other.messages.length, 0); assert.equal(other.opened.length, 0);
});
test('worker discards malformed or foreign push event types', async () => {
  for (const data of [null, {}, { ...payload, chat_id: -1 }, { ...payload, type: 'other' }]) {
    const f = worker(); await f.dispatch('push', data); assert.equal(f.shown.length, 0);
  }
});
