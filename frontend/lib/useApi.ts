"use client";

import { useCallback, useEffect, useRef, useState } from "react";

// Results stay in memory so going back to a section shows its last data at once, then refreshes it.
const cache = new Map<string, unknown>();
const subscribers = new Set<(prefix: string) => void>();

/** Refetch every mounted hook whose key starts with `prefix`. */
export const invalidate = (prefix: string) => subscribers.forEach((fn) => fn(prefix));

export type Resource<T> = { data: T | undefined; error: string | undefined; loading: boolean; reload: () => Promise<void> };

export function useApi<T>(key: string | null, fetcher: () => Promise<T>): Resource<T> {
  const fetchRef = useRef(fetcher);
  fetchRef.current = fetcher;
  const token = useRef(0);
  const [state, setState] = useState<{ data?: T; error?: string; loading: boolean }>({ loading: !!key });

  const reload = useCallback(async () => {
    if (!key) return;
    const mine = ++token.current;
    try {
      const data = await fetchRef.current();
      cache.set(key, data);
      if (mine === token.current) setState({ data, loading: false });
    } catch (e) {
      if (mine === token.current) setState((s) => ({ ...s, error: (e as Error).message, loading: false }));
    }
  }, [key]);

  useEffect(() => {
    setState({ data: key ? (cache.get(key) as T | undefined) : undefined, loading: !!key });
    reload();
    return () => { token.current++; };
  }, [key, reload]);

  useEffect(() => {
    const fn = (prefix: string) => { if (key && key.startsWith(prefix)) reload(); };
    subscribers.add(fn);
    return () => { subscribers.delete(fn); };
  }, [key, reload]);

  return { data: state.data, error: state.error, loading: state.loading, reload };
}
