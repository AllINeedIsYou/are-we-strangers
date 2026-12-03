/** Request-scoped cancellation, including browsers without AbortSignal.any/timeout. */
export function requestSignal(sources: readonly (AbortSignal | undefined)[] = [], timeoutMs?: number) {
  const controller = new AbortController();
  const cleanups: (() => void)[] = [];
  let timer: ReturnType<typeof setTimeout> | undefined;
  const dispose = () => { if (timer !== undefined) clearTimeout(timer); cleanups.splice(0).forEach(remove => remove()); };
  const abort = (reason: unknown) => { if (!controller.signal.aborted) controller.abort(reason); dispose(); };
  for (const source of sources) {
    if (!source) continue;
    if (source.aborted) { abort(source.reason); break; }
    const relay = () => abort(source.reason);
    source.addEventListener('abort', relay, { once: true });
    cleanups.push(() => source.removeEventListener('abort', relay));
  }
  if (!controller.signal.aborted && timeoutMs !== undefined) {
    timer = setTimeout(() => abort(new DOMException('Request timed out', 'TimeoutError')), timeoutMs);
  }
  return { signal: controller.signal, dispose };
}
