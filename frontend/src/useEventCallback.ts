import { useCallback, useLayoutEffect, useRef } from 'react';

/** Stable identity for memoized rows, with the latest committed chat context. */
export default function useEventCallback<Args extends unknown[], Result>(handler: (...args: Args) => Result) {
  const current = useRef(handler);
  useLayoutEffect(() => { current.current = handler; });
  return useCallback((...args: Args) => current.current(...args), []);
}
