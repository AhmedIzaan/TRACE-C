"use client";

import { OverflowMenuHorizontal } from "@carbon/icons-react";
import { useEffect, useId, useRef, useState } from "react";

export type Action = { label: string; onSelect: () => void };

/** The less-used actions on a row, behind one button. Escape and a click outside close it; focus returns to the button. The clicks never reach the row (a row click opens the viewer). */
export default function ActionMenu({ label, actions }: { label: string; actions: Action[] }) {
  const [open, setOpen] = useState(false);
  const id = useId();
  const root = useRef<HTMLDivElement>(null);
  const button = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => { if (e.key === "Escape") { e.stopPropagation(); setOpen(false); button.current?.focus(); } };
    const onDown = (e: PointerEvent) => { if (!root.current?.contains(e.target as Node)) setOpen(false); };
    window.addEventListener("keydown", onKey, true);
    window.addEventListener("pointerdown", onDown);
    return () => { window.removeEventListener("keydown", onKey, true); window.removeEventListener("pointerdown", onDown); };
  }, [open]);
  if (actions.length === 0) return null;
  return (
    <div className="actmenu" ref={root} onClick={(e) => e.stopPropagation()}>
      <button ref={button} type="button" className="btn btn--ghost btn--sm btn--icon" aria-label={label} aria-expanded={open} aria-controls={id} onClick={() => setOpen((o) => !o)}>
        <OverflowMenuHorizontal size={16} aria-hidden />
      </button>
      {open && (
        <ul id={id} className="menu__panel actmenu__panel">
          {actions.map((a) => (
            <li key={a.label}><button type="button" className="menu__item actmenu__item" onClick={() => { setOpen(false); a.onSelect(); }}>{a.label}</button></li>
          ))}
        </ul>
      )}
    </div>
  );
}
