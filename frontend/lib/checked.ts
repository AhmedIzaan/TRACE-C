"use client";

import { useCallback, useMemo, useSyncExternalStore } from "react";

// "Checked" is the reviewer's own tick on an item. It lives in this browser only (the backend has no
// review state yet), keyed per project.
const listeners = new Set<() => void>();
const storageKey = (projectId: string) => `plan-review.checked.${projectId}`;

function subscribe(fn: () => void) {
  listeners.add(fn);
  window.addEventListener("storage", fn);
  return () => { listeners.delete(fn); window.removeEventListener("storage", fn); };
}

export function useChecked(projectId: string) {
  const raw = useSyncExternalStore(subscribe, () => localStorage.getItem(storageKey(projectId)) ?? "", () => "");
  const set = useMemo(() => new Set<string>(raw ? raw.split("\n") : []), [raw]);

  const toggle = useCallback((id: string) => {
    const next = new Set(set);
    if (next.has(id)) next.delete(id); else next.add(id);
    localStorage.setItem(storageKey(projectId), [...next].join("\n"));
    listeners.forEach((fn) => fn());
  }, [projectId, set]);

  return { checked: set, toggle };
}
