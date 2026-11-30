"use client";

import { ChevronDown } from "@/components/icons";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useId, useRef, useState, type ReactNode } from "react";

export type NavLink = { href?: string; label: string; icon?: ReactNode; onSelect?: () => void };

/** A disclosure for the links that do not fit in the bar: a button that opens a short list. Escape and a click outside close it, and so does going to another page; focus goes back to the button. */
export default function NavMenu({ label, links, className, title, ariaLabel }: { label: ReactNode; links: NavLink[]; className?: string; title?: string; ariaLabel?: string }) {
  const [open, setOpen] = useState(false);
  const id = useId();
  const root = useRef<HTMLDivElement>(null);
  const button = useRef<HTMLButtonElement>(null);
  const path = usePathname();
  useEffect(() => setOpen(false), [path]);
  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => { if (e.key === "Escape") { setOpen(false); button.current?.focus(); } };
    const onDown = (e: PointerEvent) => { if (!root.current?.contains(e.target as Node)) setOpen(false); };
    window.addEventListener("keydown", onKey);
    window.addEventListener("pointerdown", onDown);
    return () => { window.removeEventListener("keydown", onKey); window.removeEventListener("pointerdown", onDown); };
  }, [open]);
  if (links.length === 0) return null;
  return (
    <div className={`menu${className ? ` ${className}` : ""}`} ref={root}>
      <button ref={button} type="button" title={title} aria-label={ariaLabel} className="btn btn--ghost btn--sm menu__button" aria-expanded={open} aria-controls={id} onClick={() => setOpen((o) => !o)}>
        {label} <ChevronDown size={16} aria-hidden className="menu__chev" />
      </button>
      {open && (
        <ul id={id} className="menu__panel">
          {links.map((l) => (
            <li key={l.label}>{l.href
              ? <Link href={l.href} className="menu__item">{l.icon}<span>{l.label}</span></Link>
              : <button type="button" className="menu__item menu__action" onClick={() => { setOpen(false); l.onSelect?.(); }}>{l.icon}<span>{l.label}</span></button>}</li>
          ))}
        </ul>
      )}
    </div>
  );
}
