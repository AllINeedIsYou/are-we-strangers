import { ApiError, apiRequest, friendlyError } from './authApi.ts';

export type PushConfig = { enabled: boolean; public_key: string | null };
export type PushData = { endpoint: string; p256dh: string; auth: string };
export type DeviceSubscription = { data: PushData; unsubscribe: () => Promise<boolean> };
export type PushEnvironment = {
  supported: () => boolean;
  permission: () => NotificationPermission;
  requestPermission: () => Promise<NotificationPermission>;
  subscription: () => Promise<DeviceSubscription | null>;
  subscribe: (key: string) => Promise<DeviceSubscription>;
  optedIn: (userId: number) => boolean;
  remember: (userId: number, enabled: boolean) => void;
};
export type PushApi = {
  config: (signal: AbortSignal) => Promise<PushConfig>;
  status: (endpoint: string, signal: AbortSignal) => Promise<boolean>;
  save: (data: PushData, signal: AbortSignal) => Promise<void>;
  remove: (endpoint: string, signal: AbortSignal) => Promise<void>;
};
export type PushSnapshot = {
  supported: boolean; configured: boolean; enabled: boolean;
  permission: NotificationPermission; loading: boolean; busy: boolean; error: string;
};

export function makePushApi(userId: number): PushApi {
  const headers = { 'X-Push-User': String(userId) };
  async function subscribed(path: string, body: unknown, signal: AbortSignal, method = 'POST') {
    const result = await apiRequest<{ subscribed: boolean }>(path, body, { signal, headers, method });
    if (typeof result?.subscribed !== 'boolean') throw new ApiError(502, 'Сервер вернул неверный ответ уведомлений');
    return result.subscribed;
  }
  return {
    config: async signal => {
      const result = await apiRequest<PushConfig>('/api/push/config', undefined, { signal, headers });
      if (typeof result?.enabled !== 'boolean' || (result.enabled && typeof result.public_key !== 'string')) throw new ApiError(502, 'Не удалось загрузить настройки уведомлений');
      return result;
    },
    status: (endpoint, signal) => subscribed('/api/push/subscription/status', { endpoint }, signal),
    save: async (data, signal) => { if (!await subscribed('/api/push/subscription', data, signal)) throw new ApiError(502, 'Подписка не сохранена'); },
    remove: async (endpoint, signal) => { if (await subscribed('/api/push/subscription', { endpoint }, signal, 'DELETE')) throw new ApiError(502, 'Подписка не отключена'); },
  };
}

export function applicationKey(value: string): Uint8Array<ArrayBuffer> {
  const raw = atob(value.replace(/-/g, '+').replace(/_/g, '/') + '='.repeat((4 - value.length % 4) % 4));
  return Uint8Array.from(raw, char => char.charCodeAt(0));
}

function deviceSubscription(subscription: PushSubscription): DeviceSubscription {
  const value = subscription.toJSON();
  if (!value.endpoint || !value.keys?.p256dh || !value.keys?.auth) throw new Error('Браузер не вернул ключи уведомлений');
  return { data: { endpoint: value.endpoint, p256dh: value.keys.p256dh, auth: value.keys.auth }, unsubscribe: () => subscription.unsubscribe() };
}

async function registration() {
  await navigator.serviceWorker.register('/push-sw.js', { scope: '/', updateViaCache: 'none' });
  let timer: ReturnType<typeof setTimeout> | undefined;
  try {
    return await Promise.race([
      navigator.serviceWorker.ready,
      new Promise<never>((_, reject) => { timer = setTimeout(() => reject(new Error('Не удалось запустить уведомления. Попробуй ещё раз')), 15_000); }),
    ]);
  } finally { clearTimeout(timer); }
}

export const browserPush: PushEnvironment = {
  supported: () => window.isSecureContext && 'serviceWorker' in navigator && 'PushManager' in window && 'Notification' in window,
  permission: () => 'Notification' in window ? Notification.permission : 'default',
  requestPermission: () => Notification.requestPermission(),
  subscription: async () => { const subscription = await (await registration()).pushManager.getSubscription(); return subscription ? deviceSubscription(subscription) : null; },
  subscribe: async key => deviceSubscription(await (await registration()).pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: applicationKey(key) })),
  optedIn: userId => { try { return localStorage.getItem(`aws.push.enabled.${userId}`) === 'true'; } catch { return false; } },
  remember: (userId, enabled) => { try { localStorage.setItem(`aws.push.enabled.${userId}`, String(enabled)); } catch { /* Server remains the source of truth. */ } },
};

export class PushNotifications {
  private listeners = new Set<() => void>();
  private snapshot: PushSnapshot;
  private active = false;
  private epoch = 0;
  private abort = new AbortController();
  private config: PushConfig | null = null;
  private userId: number;
  private api: PushApi;
  private env: PushEnvironment;
  private onExpired: () => void;
  constructor(userId: number, api: PushApi, env: PushEnvironment, onExpired: () => void) {
    this.userId = userId; this.api = api; this.env = env; this.onExpired = onExpired;
    this.snapshot = { supported: env.supported(), configured: false, enabled: false, permission: env.permission(), loading: false, busy: false, error: '' };
  }
  getSnapshot = () => this.snapshot;
  subscribe = (listener: () => void) => { this.listeners.add(listener); return () => { this.listeners.delete(listener); }; };
  private update(patch: Partial<PushSnapshot>) { this.snapshot = { ...this.snapshot, ...patch }; for (const listener of this.listeners) listener(); }
  private current(epoch: number) { return this.active && epoch === this.epoch; }
  private failed(error: unknown) {
    if (error instanceof ApiError && error.status === 401) this.onExpired();
    else this.update({ error: error instanceof ApiError ? friendlyError(error) : error instanceof Error ? error.message : 'Не удалось настроить уведомления' });
  }
  start() { if (this.active) return; this.active = true; this.epoch++; this.abort = new AbortController(); void this.refresh(); }
  stop() { this.active = false; this.epoch++; this.abort.abort(); this.update({ loading: false, busy: false }); }
  refresh = async () => {
    if (!this.active || !this.snapshot.supported || this.snapshot.busy || this.snapshot.loading) return;
    const epoch = this.epoch;
    this.update({ loading: true, error: '', permission: this.env.permission() });
    try {
      const config = await this.api.config(this.abort.signal);
      if (!this.current(epoch)) return;
      this.config = config; this.update({ configured: config.enabled });
      const subscription = await this.env.subscription();
      if (!this.current(epoch)) return;
      let enabled = false;
      if (subscription) {
        if (config.enabled && this.env.permission() === 'granted' && this.env.optedIn(this.userId)) {
          await this.api.save(subscription.data, this.abort.signal);
          enabled = true;
        } else enabled = await this.api.status(subscription.data.endpoint, this.abort.signal);
      }
      if (this.current(epoch)) this.update({ enabled: enabled && this.env.permission() === 'granted' });
    } catch (error) { if (this.current(epoch)) this.failed(error); }
    finally { if (this.current(epoch)) this.update({ loading: false }); }
  };
  enable = async () => {
    if (!this.active || this.snapshot.busy || this.snapshot.loading || !this.config?.enabled || !this.config.public_key) return;
    const epoch = this.epoch;
    this.update({ busy: true, error: '' });
    try {
      // This call happens directly in the click handler, before any other await.
      const permission = await this.env.requestPermission();
      if (!this.current(epoch)) return;
      this.update({ permission });
      if (permission !== 'granted') { this.update({ error: permission === 'denied' ? 'Уведомления запрещены. Разреши их в настройках браузера для этого сайта' : 'Разрешение не получено. Можно попробовать ещё раз' }); return; }
      let subscription = await this.env.subscription();
      if (!this.current(epoch)) return;
      if (!subscription) subscription = await this.env.subscribe(this.config.public_key);
      if (!this.current(epoch)) return;
      await this.api.save(subscription.data, this.abort.signal);
      if (!this.current(epoch)) return;
      this.env.remember(this.userId, true); this.update({ enabled: true });
    } catch (error) { if (this.current(epoch)) this.failed(error); }
    finally { if (this.current(epoch)) this.update({ busy: false }); }
  };
  disable = async () => {
    if (!this.active || this.snapshot.busy || this.snapshot.loading) return;
    const epoch = this.epoch;
    this.update({ busy: true, error: '' });
    try {
      const subscription = await this.env.subscription();
      if (!this.current(epoch)) return;
      if (subscription) await this.api.remove(subscription.data.endpoint, this.abort.signal);
      if (!this.current(epoch)) return;
      this.env.remember(this.userId, false); this.update({ enabled: false });
      // Retain the browser endpoint: another signed-in account may now own it.
    } catch (error) { if (this.current(epoch)) this.failed(error); }
    finally { if (this.current(epoch)) this.update({ busy: false }); }
  };
}
