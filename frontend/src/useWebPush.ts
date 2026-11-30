import { useEffect, useMemo, useRef, useSyncExternalStore } from 'react';
import { browserPush, makePushApi, PushNotifications } from './pushNotifications';

export type PushTarget = { user_id: number; chat_id: number };
type Context = { userId: number | null; chatId: number | null; visible: boolean };
export function isPushTarget(value: unknown): value is PushTarget {
  const target = value as PushTarget | null;
  return !!target && Number.isSafeInteger(target.user_id) && target.user_id > 0 && Number.isSafeInteger(target.chat_id) && target.chat_id > 0;
}

export default function useWebPush(userId: number | null, context: Context, onOpen: (target: PushTarget) => void, onExpired: () => void) {
  const handlers = useRef({ context, onOpen, onExpired }); handlers.current = { context, onOpen, onExpired };
  const store = useMemo(() => userId === null ? null : new PushNotifications(userId, makePushApi(userId), browserPush, () => handlers.current.onExpired()), [userId]);
  useEffect(() => {
    store?.start();
    const refresh = () => { if (document.visibilityState === 'visible') void store?.refresh(); };
    window.addEventListener('focus', refresh); window.addEventListener('online', refresh); window.addEventListener('storage', refresh);
    document.addEventListener('visibilitychange', refresh);
    return () => {
      store?.stop();
      window.removeEventListener('focus', refresh); window.removeEventListener('online', refresh); window.removeEventListener('storage', refresh);
      document.removeEventListener('visibilitychange', refresh);
      if (userId !== null && 'serviceWorker' in navigator) {
        void navigator.serviceWorker.getRegistration('/').then(reg => reg?.active?.postMessage({ type: 'push.clear', user_id: userId }));
      }
    };
  }, [store, userId]);
  useEffect(() => {
    if (!('serviceWorker' in navigator)) return;
    const message = (event: MessageEvent) => {
      if (event.data?.type === 'push.context') event.ports[0]?.postMessage({ ...handlers.current.context, visible: handlers.current.context.visible && document.visibilityState === 'visible' && document.hasFocus() });
      if (event.data?.type === 'push.open' && isPushTarget(event.data)) handlers.current.onOpen(event.data);
    };
    navigator.serviceWorker.addEventListener('message', message);
    return () => navigator.serviceWorker.removeEventListener('message', message);
  }, []);
  return store;
}

export function usePushSnapshot(store: PushNotifications) {
  return useSyncExternalStore(store.subscribe, store.getSnapshot);
}
