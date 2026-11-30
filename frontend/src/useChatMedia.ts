import { useCallback, useEffect, useRef, useState } from 'react';
import { ApiError, friendlyError } from './authApi';
import { mediaApi, type GalleryItem, type GalleryKind } from './mediaApi';

export default function useChatMedia(chatId: number | undefined, kind: GalleryKind, enabled: boolean, onExpired?: () => void) {
  const [items, setItems] = useState<GalleryItem[]>([]), [next, setNext] = useState<number | null>(null);
  const [loading, setLoading] = useState(false), [error, setError] = useState('');
  const queryKey = `${chatId ?? ''}:${kind}`;
  const [requested, setRequested] = useState('');
  const epoch = useRef(0), pending = useRef(false), controller = useRef<AbortController | null>(null);
  const expired = useRef(onExpired); expired.current = onExpired;
  const load = useCallback(async (before?: number) => {
    if (!chatId || !enabled || pending.current) return;
    pending.current = true; const revision = epoch.current;
    const abort = new AbortController(); controller.current = abort;
    setRequested(queryKey); setLoading(true); setError('');
    try {
      const page = await mediaApi.gallery(chatId, kind, before, abort.signal);
      if (revision !== epoch.current || abort.signal.aborted) return;
      setItems(previous => before ? [...previous, ...page.items] : page.items); setNext(page.next_before_id);
    } catch (caught) {
      if (revision !== epoch.current || abort.signal.aborted) return;
      if (caught instanceof ApiError && caught.status === 401) expired.current?.();
      else setError(friendlyError(caught));
    } finally { if (revision === epoch.current) { pending.current = false; setLoading(false); } }
  }, [chatId, kind, enabled, queryKey]);
  useEffect(() => {
    epoch.current++; pending.current = false; setItems([]); setNext(null); setError('');
    void load();
    const refresh = () => { epoch.current++; controller.current?.abort(); pending.current = false; void load(); };
    window.addEventListener('aws-media-changed', refresh); window.addEventListener('focus', refresh);
    return () => { epoch.current++; pending.current = false; controller.current?.abort(); window.removeEventListener('aws-media-changed', refresh); window.removeEventListener('focus', refresh); };
  }, [load]);
  return { items: requested === queryKey ? items : [], loading: !!chatId && enabled && (requested !== queryKey || loading), error: requested === queryKey ? error : '', hasMore: requested === queryKey && next !== null, retry: () => load(), more: () => next === null ? Promise.resolve() : load(next) };
}
