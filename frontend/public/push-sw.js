/* Push only: no fetch handler and no caching of messages, cookies, or API responses. */
self.addEventListener('install', event => event.waitUntil(self.skipWaiting()));
self.addEventListener('activate', event => event.waitUntil(self.clients.claim()));

function validTarget(data) {
  return data && Number.isSafeInteger(data.user_id) && data.user_id > 0 && Number.isSafeInteger(data.chat_id) && data.chat_id > 0;
}

async function currentUser() {
  const response = await fetch('/api/auth/me', { credentials: 'include', cache: 'no-store' });
  return response.ok ? response.json() : null;
}

function context(client) {
  return new Promise(resolve => {
    const channel = new MessageChannel();
    const timer = setTimeout(() => { channel.port1.close(); resolve(null); }, 500);
    channel.port1.onmessage = event => { clearTimeout(timer); channel.port1.close(); resolve(event.data); };
    client.postMessage({ type: 'push.context' }, [channel.port2]);
  });
}

async function showPush(data) {
  if (!validTarget(data) || data.type !== 'message.created') return;
  const user = await currentUser();
  if (user?.id !== data.user_id) return;
  const mutedResponse = await fetch('/api/user/me/muted-chats', { credentials: 'include', cache: 'no-store' });
  if (!mutedResponse.ok) return;
  const muted = await mutedResponse.json();
  if (!Array.isArray(muted.chat_ids) || muted.chat_ids.includes(data.chat_id)) return;
  const windows = await self.clients.matchAll({ type: 'window', includeUncontrolled: true });
  const contexts = await Promise.all(windows.map(context));
  if (contexts.some(value => value?.visible && value.userId === data.user_id && value.chatId === data.chat_id)) return;
  // Recheck after awaits so a logout/account switch cannot expose a stale notification.
  if ((await currentUser())?.id !== data.user_id) return;
  await self.registration.showNotification('Are we strangers?', {
    body: 'Новое сообщение', icon: '/apple-touch-icon.png', badge: '/favicon.png',
    tag: `aws-message-${data.user_id}-${data.chat_id}`, renotify: false,
    data: { user_id: data.user_id, chat_id: data.chat_id },
  });
}

self.addEventListener('push', event => {
  event.waitUntil((async () => {
    try { await showPush(event.data?.json()); } catch { /* Fail closed if account/settings cannot be verified. */ }
  })());
});

self.addEventListener('notificationclick', event => {
  event.notification.close();
  event.waitUntil((async () => {
    const data = event.notification.data;
    if (!validTarget(data)) return;
    let user;
    try { user = await currentUser(); } catch { return; }
    const windows = await self.clients.matchAll({ type: 'window', includeUncontrolled: true });
    const existing = windows.find(client => new URL(client.url).origin === self.location.origin && new URL(client.url).pathname === '/');
    if (existing) {
      await existing.focus();
      if (user?.id === data.user_id) existing.postMessage({ ...data, type: 'push.open' });
    } else {
      const url = new URL('/', self.location.origin);
      if (user?.id === data.user_id) { url.searchParams.set('push_chat', String(data.chat_id)); url.searchParams.set('push_user', String(data.user_id)); }
      await self.clients.openWindow(url.href);
    }
  })());
});

self.addEventListener('message', event => {
  if (event.data?.type !== 'push.clear' || !Number.isSafeInteger(event.data.user_id)) return;
  event.waitUntil(self.registration.getNotifications().then(notifications => {
    for (const notification of notifications) if (notification.data?.user_id === event.data.user_id) notification.close();
  }));
});
