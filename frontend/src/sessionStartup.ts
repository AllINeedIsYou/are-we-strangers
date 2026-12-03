import { ApiError, authApi, type Account } from './authApi.ts';
import { requestSignal } from './requestSignal.ts';

export const startupTimeoutMs = 120_000;

/** Only this read-only session check retries while a sleeping host wakes up. */
export async function waitForSession(signal: AbortSignal,
  read: (signal: AbortSignal, timeoutMs: number) => Promise<Account> = authApi.me): Promise<Account> {
  const scope = requestSignal([signal], startupTimeoutMs);
  const deadline = Date.now() + startupTimeoutMs;
  try {
    while (!scope.signal.aborted) {
      try { return await read(scope.signal, Math.max(1, deadline - Date.now())); }
      catch (error) {
        if (scope.signal.aborted) throw scope.signal.reason;
        if (!(error instanceof ApiError) || ![0, 200, 502, 503, 504].includes(error.status)) throw error;
        await new Promise<void>((resolve, reject) => {
          const abort = () => { clearTimeout(timer); reject(scope.signal.reason); };
          const timer = setTimeout(() => { scope.signal.removeEventListener('abort', abort); resolve(); }, 2_000);
          scope.signal.addEventListener('abort', abort, { once: true });
          if (scope.signal.aborted) abort();
        });
      }
    }
    throw scope.signal.reason;
  } finally { scope.dispose(); }
}
