"use client";

import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { createContext, useCallback, useContext, useMemo, useState } from "react";
import type { Box } from "./api";

export type Layer = "sheet" | "seal" | "reference" | "citation" | "unresolved" | "view" | "table" | "fact" | "note" | "section" | "hit" | "unread" | "image" | "area";
export type Tone = "ink" | "blue" | "red" | "green" | "amber";

/** One thing drawn on a page, in PDF points. */
export type Overlay = { key: string; layer: Layer; box: Box; label: string; sub?: string; tone: Tone };

type Viewer = {
  pageId: string | null;
  focus: string | null;
  extra: Overlay[];
  expanded: boolean;
  open: (pageId: string, options?: { focus?: string | null; extra?: Overlay[] }) => void;
  focusOn: (key: string | null) => void;
  close: () => void;
  toggleExpanded: () => void;
};

const Ctx = createContext<Viewer | null>(null);

export const useViewer = () => {
  const value = useContext(Ctx);
  if (!value) throw new Error("useViewer needs a ViewerProvider");
  return value;
};

/** The open page and the focused item live in the URL (?p=&f=), so a view can be shared and Back works. */
export function ViewerProvider({ children }: { children: React.ReactNode }) {
  const router = useRouter();
  const pathname = usePathname();
  const params = useSearchParams();
  const [extra, setExtra] = useState<Overlay[]>([]);
  const [expanded, setExpanded] = useState(false);

  const pageId = params.get("p");
  const focus = params.get("f");

  const write = useCallback((changes: Record<string, string | null>) => {
    const next = new URLSearchParams(params.toString());
    for (const [k, v] of Object.entries(changes)) { if (v) next.set(k, v); else next.delete(k); }
    const qs = next.toString();
    router.replace(qs ? `${pathname}?${qs}` : pathname, { scroll: false });
  }, [params, pathname, router]);

  const value = useMemo<Viewer>(() => ({
    pageId, focus, extra, expanded,
    open: (id, options) => { setExtra(options?.extra ?? []); write({ p: id, f: options?.focus ?? null }); },
    focusOn: (key) => write({ f: key }),
    close: () => { setExtra([]); setExpanded(false); write({ p: null, f: null }); },
    toggleExpanded: () => setExpanded((e) => !e),
  }), [pageId, focus, extra, expanded, write]);

  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}
