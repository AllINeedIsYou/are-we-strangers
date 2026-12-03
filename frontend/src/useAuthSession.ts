import { useCallback, useEffect, useRef, useState } from 'react';
import { ApiError, authApi, friendlyError, type Account } from './authApi';
import { waitForSession } from './sessionStartup';

export default function useAuthSession() {
  const [user, setUser] = useState<Account | null>(null);
  const [checking, setChecking] = useState(true);
  const [sessionError, setSessionError] = useState('');
  const [waiting, setWaiting] = useState(false);
  const revision = useRef(0);
  const controller = useRef<AbortController | null>(null);

  const acceptUser = useCallback((account: Account) => {
    revision.current += 1;
    controller.current?.abort();
    setUser(account);
    setChecking(false);
    setWaiting(false);
    setSessionError('');
  }, []);
  const clearUser = useCallback(() => {
    revision.current += 1;
    controller.current?.abort();
    setUser(null);
    setChecking(false);
    setWaiting(false);
    setSessionError('');
  }, []);
  const refresh = useCallback(async () => {
    const current = ++revision.current;
    controller.current?.abort();
    const abort = new AbortController();
    const notice = setTimeout(() => { if (revision.current === current) setWaiting(true); }, 4_000);
    controller.current = abort;
    setChecking(true);
    setWaiting(false);
    setSessionError('');
    try {
      const account = await waitForSession(abort.signal);
      if (revision.current === current && !abort.signal.aborted) setUser(account);
    } catch (error) {
      if (revision.current !== current) return;
      if (error instanceof ApiError && error.status === 401) setUser(null);
      else setSessionError(error instanceof Error && error.name === 'TimeoutError'
        ? 'Сервер пока не ответил. Нажми «Проверить вход ещё раз»'
        : friendlyError(error));
    } finally {
      clearTimeout(notice);
      if (revision.current === current) { setChecking(false); setWaiting(false); }
    }
  }, []);
  useEffect(() => {
    void refresh();
    return () => { revision.current += 1; controller.current?.abort(); };
  }, [refresh]);
  useEffect(() => {
    if (!user) return;
    const userId = user.id;
    let pending: AbortController | null = null;
    const sync = async () => {
      if (document.visibilityState !== 'visible') return;
      pending?.abort();
      const abort = new AbortController(); pending = abort;
      const started = revision.current;
      try {
        const current = await authApi.me(abort.signal);
        if (abort.signal.aborted || revision.current !== started) return;
        if (current.id === userId) acceptUser(current);
        else clearUser();
      } catch (error) {
        if (!abort.signal.aborted && revision.current === started && error instanceof ApiError && error.status === 401) clearUser();
      }
    };
    const profileChanged = (event: Event) => { if ((event as CustomEvent).detail?.user_id === userId) void sync(); };
    window.addEventListener('aws-profile-updated', profileChanged);
    window.addEventListener('focus', sync);
    document.addEventListener('visibilitychange', sync);
    return () => { pending?.abort(); window.removeEventListener('aws-profile-updated', profileChanged); window.removeEventListener('focus', sync); document.removeEventListener('visibilitychange', sync); };
  }, [user?.id, acceptUser, clearUser]);

  return { user, checking, waiting, sessionError, acceptUser, clearUser, refresh };
}
