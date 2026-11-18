"use client";

import { useEffect, useRef } from "react";

const FALLBACK_MS = 2000;

/**
 * Live progress from the server (T4.1, K8): opens a server-sent events stream while `url` is set and calls `onEvent` with each
 * progress snapshot. The browser reconnects by itself after a drop (the server starts again from the current state, so nothing is
 * missed). The server ends the stream when nothing is running; this then closes it, calls `onEnd`, and keeps polling only while `url` stays set. If the stream cannot be
 * opened (a proxy that blocks it, an old browser), `onTick` is called every two seconds instead, so the screen still updates.
 * `url` null = off. Cookies go along; the county is named in the URL (`?jurisdiction=`) because a stream cannot send headers.
 */
export function useLive<T>(url: string | null, handlers: { onEvent?: (data: T) => void; onEnd?: () => void; onTick?: () => void }) {
  const ref = useRef(handlers);
  ref.current = handlers;
  useEffect(() => {
    if (!url) return;
    let timer: ReturnType<typeof setInterval> | undefined;
    let closed = false;
    const poll = () => { if (!timer) timer = setInterval(() => ref.current.onTick?.(), FALLBACK_MS); };
    if (typeof EventSource === "undefined") { poll(); return () => clearInterval(timer); }
    const source = new EventSource(url, { withCredentials: true });
    source.addEventListener("progress", (e) => { try { ref.current.onEvent?.(JSON.parse((e as MessageEvent).data) as T); } catch { /* a bad line is skipped */ } });
    source.addEventListener("end", () => {
      // The server says nothing is running. If the screen still thinks it is (`url` stays set), it keeps checking until it agrees.
      closed = true; source.close(); ref.current.onEnd?.(); poll();
    });
    source.onerror = () => {
      // The browser retries on its own while `readyState` is CONNECTING; a closed stream (refused, or the server said no) falls back to polling.
      if (!closed && source.readyState === EventSource.CLOSED) { source.close(); poll(); }
    };
    return () => { closed = true; source.close(); if (timer) clearInterval(timer); };
  }, [url]);
}
