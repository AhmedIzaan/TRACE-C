"use client";

import {
  CheckmarkFilled, Download, ErrorFilled, InformationFilled, WarningAltFilled, CircleDash, InProgress, Time,
  Unlocked } from "@/components/icons";
import { useEffect, type ComponentType, type CSSProperties, type ReactNode } from "react";
import type { Icon } from "@/components/icons";
import type { Confidence } from "@/lib/api";
import { t } from "@/lib/i18n";
import Illustration, { type Scene } from "./brand/Illustration";

type IconType = Icon;
export type TagTone = "green" | "yellow" | "red" | "blue" | "gray";

export function Tag({ tone = "gray", icon: Icon, children, title }: { tone?: TagTone; icon?: IconType; children: ReactNode; title?: string }) {
  return (
    <span className={`tag tag--${tone}${Icon ? "" : " tag--text"}`} title={title}>
      {Icon && <Icon size={16} aria-hidden />}
      {children}
    </span>
  );
}

const CONFIDENCE: Record<Confidence, { tone: TagTone; icon: IconType; label: () => string }> = {
  high: { tone: "green", icon: CheckmarkFilled, label: () => t("ui.confidence.high") },
  medium: { tone: "yellow", icon: WarningAltFilled, label: () => t("ui.confidence.medium") },
  low: { tone: "red", icon: ErrorFilled, label: () => t("ui.confidence.low") },
};

/** How sure the system is: three bars and the word (never colour alone). High fills all three, medium two, low one. */
export function ConfidenceTag({ level }: { level: Confidence }) {
  const c = CONFIDENCE[level];
  const n = level === "high" ? 3 : level === "medium" ? 2 : 1;
  return (
    <span className="conf" data-level={level}>
      <span className="conf__bars" aria-hidden>{[1, 2, 3].map((i) => <i key={i} data-on={i <= n} />)}</span>
      <span className="conf__word">{c.label()}</span>
    </span>
  );
}

export const Resolved = ({ ok }: { ok: boolean }) =>
  ok ? <Tag tone="green" icon={CheckmarkFilled}>{t("ui.resolved")}</Tag> : <Tag tone="red" icon={ErrorFilled}>{t("ui.unresolved")}</Tag>;

const STATUS: Record<string, { tone: TagTone; icon: IconType; label: () => string }> = {
  idle: { tone: "gray", icon: CircleDash, label: () => t("ui.status.idle") },
  queued: { tone: "gray", icon: Time, label: () => t("ui.status.queued") },
  running: { tone: "blue", icon: InProgress, label: () => t("ui.status.running") },
  done: { tone: "green", icon: CheckmarkFilled, label: () => t("ui.status.done") },
  failed: { tone: "red", icon: ErrorFilled, label: () => t("ui.status.failed") },
  ok: { tone: "green", icon: CheckmarkFilled, label: () => t("ui.status.ok") },
  warnings: { tone: "yellow", icon: WarningAltFilled, label: () => t("ui.status.warnings") },
  blocked: { tone: "red", icon: ErrorFilled, label: () => t("ui.status.blocked") },
  checking: { tone: "blue", icon: InProgress, label: () => t("ui.status.checking") },
};

export function StatusTag({ status }: { status: string }) {
  const s = STATUS[status] ?? STATUS.idle;
  return <Tag tone={s.tone} icon={s.icon}>{s.label()}</Tag>;
}

export function Skeleton({ w, h = 14, style }: { w?: number | string; h?: number | string; style?: CSSProperties }) {
  return <div className="skeleton" style={{ width: w ?? "100%", height: h, ...style }} aria-hidden />;
}

export function TableSkeleton({ rows = 8, cols = 4 }: { rows?: number; cols?: number }) {
  return (
    <div className="skel-table" role="status" aria-label={t("ui.loading")}>
      {Array.from({ length: rows }, (_, r) => (
        <div className="skel-table__row" key={r} style={{ gridTemplateColumns: `repeat(${cols}, 1fr)` }}>
          {Array.from({ length: cols }, (_, c) => <Skeleton key={c} w={`${55 + ((r * 7 + c * 13) % 40)}%`} />)}
        </div>
      ))}
    </div>
  );
}

export function PageHead({ title, sub, actions, docTitle }: { title: ReactNode; sub?: ReactNode; actions?: ReactNode; docTitle?: string }) {
  const name = docTitle ?? (typeof title === "string" ? title : undefined);
  useEffect(() => { if (name) document.title = `${name} · TRACE-C`; }, [name]);
  return (
    <header className="page-head">
      <div className="page-head__text">
        <h1 className="page-title">{title}</h1>
        {sub && <div className="page-sub">{sub}</div>}
      </div>
      {actions && <div className="page-head__actions">{actions}</div>}
    </header>
  );
}

/** The head of a page you start work from (projects, a project's overview, a new project): the deep-green product band. Working screens
 *  (findings, the viewer, tables of evidence) keep the plain PageHead. */
export function PageBand({ title, sub, actions, docTitle, children }: { title: ReactNode; sub?: ReactNode; actions?: ReactNode; docTitle?: string; children?: ReactNode }) {
  const name = docTitle ?? (typeof title === "string" ? title : undefined);
  useEffect(() => { if (name) document.title = `${name} · TRACE-C`; }, [name]);
  return (
    <header className="band band--staff">
      <div className="band__in">
        <div className="band__head">
          <div className="band__text">
            <h1 className="band__title">{title}</h1>
            {sub && <div className="band__lead">{sub}</div>}
          </div>
          {actions && <div className="band__actions">{actions}</div>}
        </div>
        {children}
      </div>
    </header>
  );
}

/** A page the person may open but not use: it says who can, and offers the way back. Not an error, and nothing to retry. */
export function Restricted({ title, who, county }: { title: string; who: string; county?: string }) {
  return (
    <div className="page" style={{ maxWidth: 720, margin: "0 auto" }}>
      <PageHead title={title} />
      <div className="restricted" role="status">
        <Unlocked size={20} aria-hidden />
        <div>
          <strong>{who}</strong>
          <p>{county ? t("restricted.ask", { county }) : t("restricted.ask.own")}</p>
          <a href="/" className="btn btn--tertiary btn--sm">{t("restricted.back")}</a>
        </div>
      </div>
    </div>
  );
}

export type SegOption<T extends string> = { value: T; label: string; count?: number };

/** Segmented switcher (a soft pill with a sliding ink selection). */
export function Segmented<T extends string>({ value, onChange, options, label }: {
  value: T; onChange: (v: T) => void; options: SegOption<T>[]; label: string;
}) {
  const at = Math.max(0, options.findIndex((o) => o.value === value));
  return (
    <div className="seg" role="radiogroup" aria-label={label}
      style={{ "--n": options.length, "--at": at } as CSSProperties}
      onKeyDown={(e) => roving(e, options.length, at, (i) => onChange(options[i].value))}>
      <span className="seg__thumb" aria-hidden />
      {options.map((o) => (
        <button key={o.value} type="button" role="radio" aria-checked={o.value === value} tabIndex={o.value === value ? 0 : -1}
          className="seg__option" onClick={() => onChange(o.value)}>
          {o.label}{o.count !== undefined && <span className="seg__count">{o.count}</span>}
        </button>
      ))}
    </div>
  );
}

export function Tabs<T extends string>({ value, onChange, options, label }: {
  value: T; onChange: (v: T) => void; options: { value: T; label: string }[]; label: string;
}) {
  const at = Math.max(0, options.findIndex((o) => o.value === value));
  return (
    <div className="tabs" role="tablist" aria-label={label}
      onKeyDown={(e) => roving(e, options.length, at, (i) => onChange(options[i].value))}>
      {options.map((o) => (
        <button key={o.value} type="button" role="tab" className="tab" aria-selected={o.value === value} tabIndex={o.value === value ? 0 : -1}
          onClick={() => onChange(o.value)}>{o.label}</button>
      ))}
    </div>
  );
}

/** The sections of a settings page, listed down the side (across the top on narrow screens). */
export function SubNav<T extends string>({ value, onChange, options, label }: {
  value: T; onChange: (v: T) => void; options: { value: T; label: string }[]; label: string;
}) {
  const at = Math.max(0, options.findIndex((o) => o.value === value));
  return (
    <div className="subnav__list" role="tablist" aria-label={label} aria-orientation="vertical"
      onKeyDown={(e) => roving(e, options.length, at, (i) => onChange(options[i].value))}>
      {options.map((o) => (
        <button key={o.value} type="button" role="tab" className="subnav__item" aria-selected={o.value === value} tabIndex={o.value === value ? 0 : -1}
          onClick={() => onChange(o.value)}>{o.label}</button>
      ))}
    </div>
  );
}

/** Arrow keys move through a tablist or radio group and select as they go; only the selected one is in the tab order. */
function roving(e: React.KeyboardEvent<HTMLElement>, count: number, at: number, pick: (i: number) => void) {
  const step = e.key === "ArrowRight" || e.key === "ArrowDown" ? 1 : e.key === "ArrowLeft" || e.key === "ArrowUp" ? -1 : 0;
  if (!step && e.key !== "Home" && e.key !== "End") return;
  const next = e.key === "Home" ? 0 : e.key === "End" ? count - 1 : (at + step + count) % count;
  e.preventDefault();
  pick(next);
  (e.currentTarget.querySelectorAll<HTMLElement>("button")[next])?.focus();
}

export function Checkbox({ checked, onChange, label, hideLabel, disabled }: {
  checked: boolean; onChange: () => void; label: string; hideLabel?: boolean; disabled?: boolean;
}) {
  return (
    <label className="check" onClick={(e) => e.stopPropagation()}>
      <input type="checkbox" checked={checked} disabled={disabled} onChange={onChange} />
      <span className="check__box" aria-hidden>
        <svg viewBox="0 0 16 16" width="16" height="16"><path d="M3.5 8.4 6.6 11.5 12.5 4.8" /></svg>
      </span>
      <span className={hideLabel ? "sr-only" : "check__label"}>{label}</span>
    </label>
  );
}

export function Empty({ title, children, action, scene = "sheets" }: { title: string; children?: ReactNode; action?: ReactNode; scene?: Scene }) {
  return (
    <div className="empty enter-fade">
      <Illustration scene={scene} className="empty__art" />
      <div className="empty__body">
        <h2 className="empty__title">{title}</h2>
        {children && <p className="empty__text">{children}</p>}
        {action}
      </div>
    </div>
  );
}

export function Notice({ tone, title, children, action }: { tone: "red" | "yellow" | "green" | "blue"; title: string; children?: ReactNode; action?: ReactNode }) {
  const Icon = { red: ErrorFilled, yellow: WarningAltFilled, green: CheckmarkFilled, blue: InformationFilled }[tone];
  return (
    <div className={`notice notice--${tone}`} role={tone === "red" ? "alert" : "status"}>
      <Icon size={20} aria-hidden />
      <div className="notice__body">
        <strong>{title}</strong>
        {children && <div>{children}</div>}
      </div>
      {action}
    </div>
  );
}

/** A list that failed to load: say what happened and offer the retry. */
export function LoadError({ what, message, onRetry }: { what: string; message: string; onRetry: () => void }) {
  return (
    <Notice tone="red" title={t("ui.load_failed", { what })}
      action={<button className="btn btn--tertiary btn--sm" onClick={onRetry}>{t("edit.try_again")}</button>}>
      {message}. {t("ui.load_failed.help")}
    </Notice>
  );
}

/** Ticks live in this browser only; say so, and let the reviewer take a copy. */
export function TickNote({ count, onExport }: { count: number; onExport: () => void }) {
  return (
    <div className="tick-note helper">
      <span>{t("ui.ticks")}</span>
      <button className="btn btn--ghost btn--sm" onClick={onExport} disabled={count === 0}>
        {t("ui.ticks.export", { n: count })} <Download size={16} aria-hidden />
      </button>
    </div>
  );
}

/** Sheet numbers, page refs and coordinates read as data: set them in mono. */
export const Mono = ({ children }: { children: ReactNode }) => <span className="mono">{children}</span>;
