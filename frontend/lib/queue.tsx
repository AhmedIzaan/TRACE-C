"use client";

import { createContext, useContext, useEffect, useMemo, useState } from "react";

/** One row of the list the reviewer is working through: its tick id and where it opens in the viewer. */
export type QueueItem = {
  id: string; pageId: string; focus: string | null;
  /** True when several items share a page (links, notes): the focused box must match too. */
  exact?: boolean;
};

type QueueCtx = { items: QueueItem[]; set: (items: QueueItem[]) => void };
const Ctx = createContext<QueueCtx>({ items: [], set: () => undefined });

export function QueueProvider({ children }: { children: React.ReactNode }) {
  const [items, set] = useState<QueueItem[]>([]);
  const value = useMemo(() => ({ items, set }), [items]);
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}

export const useQueue = () => useContext(Ctx).items;

/** A page publishes the rows it shows, in order, so the viewer can step through them (n / p / mark and next). */
export function usePublishQueue(items: QueueItem[]) {
  const { set } = useContext(Ctx);
  const key = items.map((i) => `${i.id}|${i.pageId}|${i.focus ?? ""}|${i.exact ? 1 : 0}`).join("\n");
  useEffect(() => {
    set(items);
    return () => set([]);
    // The key captures everything in items that matters.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key, set]);
}
