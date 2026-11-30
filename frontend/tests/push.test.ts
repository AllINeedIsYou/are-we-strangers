import test from 'node:test';
import assert from 'node:assert/strict';
import { ApiError } from '../src/authApi.ts';
import { applicationKey, makePushApi, PushNotifications, type DeviceSubscription, type PushApi, type PushEnvironment } from '../src/pushNotifications.ts';

const tick = () => new Promise(resolve => setTimeout(resolve, 0));
function fixture() {
  let permission: NotificationPermission = 'default';
  let subscription: DeviceSubscription | null = null;
  let optIn = false, saved = 0, removed = 0, requested = 0, expired = 0;
  const device: DeviceSubscription = { data: { endpoint: 'https://fcm.googleapis.com/test', p256dh: 'key', auth: 'auth' }, unsubscribe: async () => { subscription = null; return true; } };
  const env: PushEnvironment = {
    supported: () => true, permission: () => permission,
    requestPermission: async () => { requested++; return permission; },
    subscription: async () => subscription, subscribe: async () => { subscription = device; return device; },
    optedIn: () => optIn, remember: (_, enabled) => { optIn = enabled; },
  };
  const api: PushApi = {
    config: async () => ({ enabled: true, public_key: 'public-key' }), status: async () => false,
    save: async () => { saved++; }, remove: async () => { removed++; },
  };
  const store = new PushNotifications(7, api, env, () => { expired++; });
  return { store, env, api, device, counts: () => ({ saved, removed, requested, expired }),
    grant: () => { permission = 'granted'; }, deny: () => { permission = 'denied'; },
    existing: () => { subscription = device; }, optIn: () => { optIn = true; } };
}

test('permission is requested only by explicit enable; save precedes success', async () => {
  const f = fixture(); f.store.start(); await tick();
  assert.equal(f.counts().requested, 0); assert.equal(f.counts().saved, 0);
  f.grant(); await f.store.enable();
  assert.equal(f.counts().requested, 1); assert.equal(f.counts().saved, 1); assert.equal(f.store.getSnapshot().enabled, true);
  f.store.stop();
});
test('denial and permission dismissal do not create subscriptions', async () => {
  for (const denied of [false, true]) {
    const f = fixture(); f.store.start(); await tick(); if (denied) f.deny();
    await f.store.enable(); assert.equal(f.counts().saved, 0); assert.equal(f.store.getSnapshot().enabled, false);
    assert.ok(f.store.getSnapshot().error); f.store.stop();
  }
});
test('server failure keeps enabled false and retry reuses browser subscription', async () => {
  const f = fixture(); f.store.start(); await tick(); f.grant();
  const save = f.api.save; f.api.save = async () => { throw new ApiError(503, 'Unavailable'); };
  await f.store.enable(); assert.equal(f.store.getSnapshot().enabled, false); assert.ok(f.store.getSnapshot().error);
  f.api.save = save; await f.store.enable(); assert.equal(f.store.getSnapshot().enabled, true); f.store.stop();
});
test('existing browser endpoint does not silently opt another account in', async () => {
  const f = fixture(); f.existing(); f.grant(); f.store.start(); await tick();
  assert.equal(f.counts().saved, 0); assert.equal(f.store.getSnapshot().enabled, false); f.store.stop();
});
test('explicitly enabled account rebinds existing endpoint on next login', async () => {
  const f = fixture(); f.existing(); f.grant(); f.optIn(); f.store.start(); await tick();
  assert.equal(f.counts().saved, 1); assert.equal(f.store.getSnapshot().enabled, true); f.store.stop();
});
test('failed disable does not pretend success or automatically repeat DELETE', async () => {
  const f = fixture(); f.existing(); f.grant(); f.optIn(); f.store.start(); await tick();
  f.api.remove = async () => { throw new ApiError(500, 'Unavailable'); };
  await f.store.disable(); assert.equal(f.store.getSnapshot().enabled, true); assert.ok(f.store.getSnapshot().error);
  f.api.remove = async () => {}; await f.store.disable(); assert.equal(f.store.getSnapshot().enabled, false);
  await f.store.refresh(); assert.equal(f.counts().saved, 1); f.store.stop();
});
test('stopped account ignores pending permission and cannot save under new cookie', async () => {
  const f = fixture(); f.store.start(); await tick();
  let permission!: (value: NotificationPermission) => void;
  f.env.requestPermission = () => new Promise(resolve => { permission = resolve; });
  const pending = f.store.enable(); f.store.stop(); permission('granted'); await pending;
  assert.equal(f.counts().saved, 0);
});
test('strict mode stop/start recovers pending load; expired session is reported', async () => {
  const f = fixture(); f.store.start(); f.store.stop(); f.store.start(); await tick();
  assert.equal(f.store.getSnapshot().loading, false);
  f.api.config = async () => { throw new ApiError(401, 'Expired'); };
  await f.store.refresh(); assert.equal(f.counts().expired, 1); f.store.stop();
});
test('push requests bind expected account and use authenticated DELETE', async () => {
  const previous = globalThis.fetch; const calls: RequestInit[] = [];
  globalThis.fetch = async (_input, options) => { calls.push(options!); return Response.json({ subscribed: options?.method !== 'DELETE' }); };
  try {
    const api = makePushApi(42); const signal = new AbortController().signal;
    await api.save({ endpoint: 'https://fcm.googleapis.com/test', p256dh: 'key', auth: 'auth' }, signal);
    await api.remove('https://fcm.googleapis.com/test', signal);
    assert.equal((calls[0].headers as Record<string, string>)['X-Push-User'], '42');
    assert.equal(calls[0].credentials, 'include'); assert.equal(calls[1].method, 'DELETE');
  } finally { globalThis.fetch = previous; }
});
test('VAPID base64url is converted without losing bytes', () => {
  assert.deepEqual([...applicationKey('AP_-')], [0, 255, 254]);
});
