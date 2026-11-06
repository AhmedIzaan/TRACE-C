"use client";

import { useMemo, useState } from "react";

/**
 * Arrow keys (or j / k) move through rows; Enter opens one; c ticks it.
 * Once a row is open in the viewer, moving also opens the next one, so you can step through a list.
 * Before that, moving only moves focus, so you can skim without loading a page for every key press.
 */
export function rowKeys(e: React.KeyboardEvent<HTMLElement>) {
  const target = e.target as HTMLElement;
  if (target.closest("input, textarea, select, a, button") && !target.matches("[data-row]")) return;
  const row = target.closest<HTMLElement>("[data-row]");
  if (!row) return;
  const rows = Array.from(e.currentTarget.querySelectorAll<HTMLElement>("[data-row]"));
  const at = rows.indexOf(row);
  const stepping = !!e.currentTarget.querySelector('[aria-current="true"]');
  const go = (to: HTMLElement | undefined) => {
    if (!to) return;
    to.focus();
    if (stepping) to.click();
    e.preventDefault();
  };
  if (e.key === "ArrowDown" || e.key === "j") go(rows[at + 1]);
  else if (e.key === "ArrowUp" || e.key === "k") go(rows[at - 1]);
  else if ((e.key === "Enter" || e.key === " ") && target.tagName !== "BUTTON") { row.click(); e.preventDefault(); }
  else if (e.key === "c") { row.querySelector<HTMLInputElement>('input[type="checkbox"]')?.click(); e.preventDefault(); }
}

export type Triage = "todo" | "all" | "done";

/** The shared "needs check / all / checked" split used by every checking list. */
export function useTriage<T>(items: T[] | undefined, idOf: (t: T) => string, isTodo: (t: T) => boolean, checked: Set<string>) {
  const [mode, setMode] = useState<Triage>("todo");
  const split = useMemo(() => {
    const all = items ?? [];
    const done = all.filter((t) => checked.has(idOf(t)));
    const todo = all.filter((t) => isTodo(t) && !checked.has(idOf(t)));
    return { all, done, todo };
    // idOf and isTodo are stable per page; the data and the ticks are what change.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [items, checked]);
  const shown = mode === "todo" ? split.todo : mode === "done" ? split.done : split.all;
  return { mode, setMode, shown, counts: { todo: split.todo.length, all: split.all.length, done: split.done.length } };
}

export const TRIAGE_OPTIONS = (c: { todo: number; all: number; done: number }) => [
  { value: "todo" as const, label: "Needs check", count: c.todo },
  { value: "all" as const, label: "All", count: c.all },
  { value: "done" as const, label: "Checked", count: c.done },
];
