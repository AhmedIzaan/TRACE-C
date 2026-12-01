"use client";

import Link from "next/link";
import { useId, type ReactNode } from "react";

/** The pieces a dashboard screen is made of, used by the applicant portal and the staff workspace alike: a head, a row of counts that lead
 *  to their list, and panels. */
export function DashHead({ title, sub, actions, back }: { title: ReactNode; sub?: ReactNode; actions?: ReactNode; back?: ReactNode }) {
  return (
    <header className="dashhead">
      <div className="dashhead__text">
        {back}
        <h1 className="dashhead__title">{title}</h1>
        {sub && <div className="dashhead__sub">{sub}</div>}
      </div>
      {actions && <div className="dashhead__actions">{actions}</div>}
    </header>
  );
}

export type Stat = { id: string; label: string; value: number | undefined; href: string; note?: ReactNode; strong?: boolean };

/** How many of each, each leading to that list. `strong` marks the count that is waiting for this person. */
export function Stats({ items, label }: { items: Stat[]; label: string }) {
  return (
    <ul className="stats" aria-label={label}>
      {items.map((s) => (
        <li key={s.id}>
          <Link href={s.href} className="stat" data-strong={s.strong && !!s.value ? "true" : undefined}>
            <span className="stat__label">{s.label}</span>
            <span className="stat__value">{s.value ?? "–"}</span>
            {s.note && <span className="stat__note">{s.note}</span>}
          </Link>
        </li>
      ))}
    </ul>
  );
}

export function Panel({ title, action, children, flush, className }: { title: ReactNode; action?: ReactNode; children: ReactNode; flush?: boolean; className?: string }) {
  const id = useId();
  return (
    <section className={`panel${flush ? " panel--flush" : ""}${className ? ` ${className}` : ""}`} aria-labelledby={id}>
      <div className="panel__head">
        <h2 id={id} className="panel__title">{title}</h2>
        {action && <div className="panel__action">{action}</div>}
      </div>
      <div className="panel__body">{children}</div>
    </section>
  );
}
