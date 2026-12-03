import test from 'node:test';
import assert from 'node:assert/strict';
import { apiRequest, ApiError, authApi, type Account } from '../src/authApi.ts';
import { requestSignal } from '../src/requestSignal.ts';
import { waitForSession, startupTimeoutMs } from '../src/sessionStartup.ts';

const account = { id: 1, name: 'Test', username: '@test', email: 'test@example.com', phone: '+79990000001' } as Account;
const flush = async () => { for (let i = 0; i < 8; i++) await Promise.resolve(); };

test('session requests work without either modern AbortSignal static method', async t => {
  const any = Object.getOwnPropertyDescriptor(AbortSignal, 'any')!;
  const timeout = Object.getOwnPropertyDescriptor(AbortSignal, 'timeout')!;
  Object.defineProperty(AbortSignal, 'any', { configurable: true, value: undefined });
  Object.defineProperty(AbortSignal, 'timeout', { configurable: true, value: undefined });
  let requests = 0;
  t.mock.method(globalThis, 'fetch', async (_url: string, init: RequestInit) => {
    requests++; assert.ok(init.signal instanceof AbortSignal);
    return Response.json(account);
  });
  try { assert.equal((await authApi.me(new AbortController().signal)).id, 1); assert.equal(requests, 1); }
  finally { Object.defineProperty(AbortSignal, 'any', any); Object.defineProperty(AbortSignal, 'timeout', timeout); }
});

test('request cleanup removes cancellation listeners and completed request timers', t => {
  t.mock.timers.enable({ apis: ['setTimeout'] });
  const parent = new AbortController();
  const remove = t.mock.method(parent.signal, 'removeEventListener');
  const scope = requestSignal([parent.signal], 100);
  scope.dispose(); parent.abort(); t.mock.timers.tick(101);
  assert.equal(scope.signal.aborted, false); assert.equal(remove.mock.callCount(), 1);
  const cancelled = requestSignal([parent.signal]);
  assert.equal(cancelled.signal.aborted, true);
});

test('HTTP timeout includes reading the response body and releases the request', async t => {
  t.mock.timers.enable({ apis: ['setTimeout'] });
  t.mock.method(globalThis, 'fetch', async (_url: string, init: RequestInit) => ({
    status: 200, ok: true,
    json: () => new Promise((_resolve, reject) => init.signal!.addEventListener('abort', () => reject(init.signal!.reason), { once: true })),
  }));
  const result = assert.rejects(apiRequest('/api/test', undefined, { timeoutMs: 100 }),
    (error: unknown) => error instanceof ApiError && error.status === 0 && error.message.includes('долго'));
  await flush(); t.mock.timers.tick(101); await result;
});

test('cold startup keeps waiting past 15 and 30 seconds and accepts a 65-second response', async t => {
  t.mock.timers.enable({ apis: ['setTimeout', 'Date'] });
  let resolved = false;
  const pending = waitForSession(new AbortController().signal, async (_signal, timeoutMs) => {
    assert.equal(timeoutMs, startupTimeoutMs);
    return new Promise(resolve => setTimeout(() => resolve(account), 65_000));
  }).then(value => { resolved = true; return value; });
  t.mock.timers.tick(31_000); await flush(); assert.equal(resolved, false);
  t.mock.timers.tick(34_000); assert.equal((await pending).id, 1);
});

test('startup retries a temporary unavailable response but treats 401 as signed out', async t => {
  t.mock.timers.enable({ apis: ['setTimeout', 'Date'] });
  let attempts = 0;
  const result = assert.rejects(waitForSession(new AbortController().signal, async () => {
    throw new ApiError(++attempts === 1 ? 503 : 401, 'fixture');
  }), (error: unknown) => error instanceof ApiError && error.status === 401);
  await flush(); assert.equal(attempts, 1); t.mock.timers.tick(2_000); await result;
  assert.equal(attempts, 2);
});

test('startup stops at its deadline and cancellation prevents a queued retry', async t => {
  t.mock.timers.enable({ apis: ['setTimeout', 'Date'] });
  const timed = assert.rejects(waitForSession(new AbortController().signal, async () => { throw new ApiError(503, 'fixture'); }),
    (error: unknown) => error instanceof DOMException && error.name === 'TimeoutError');
  await flush(); t.mock.timers.tick(startupTimeoutMs); await timed;
  const parent = new AbortController(); let calls = 0;
  const cancelled = assert.rejects(waitForSession(parent.signal, async () => { calls++; throw new ApiError(0, 'fixture'); }),
    (error: unknown) => error instanceof DOMException && error.name === 'AbortError');
  await flush(); parent.abort(); await cancelled; t.mock.timers.tick(3_000); assert.equal(calls, 1);
});

test('write requests never automatically retry a network failure', async t => {
  let calls = 0;
  t.mock.method(globalThis, 'fetch', async () => { calls++; throw new TypeError('network fixture'); });
  await assert.rejects(authApi.login('@test', 'secret'), ApiError);
  assert.equal(calls, 1);
});
