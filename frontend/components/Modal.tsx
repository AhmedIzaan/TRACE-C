"use client";

import { Close } from "@carbon/icons-react";
import { useEffect, useId, useRef, type ReactNode } from "react";
import { t } from "@/lib/i18n";

/** A Carbon-style dialog on the native <dialog> element: focus is trapped, Esc and the backdrop close it, the page behind is inert.
 *  `onClose` runs after any way of closing, so the parent just drops it from its state. */
export default function Modal({ title, onClose, children, footer }: { title: string; onClose: () => void; children: ReactNode; footer?: ReactNode }) {
  const ref = useRef<HTMLDialogElement>(null);
  const titleId = useId();
  useEffect(() => {
    const dialog = ref.current;
    if (dialog && !dialog.open) dialog.showModal();
  }, []);
  return (
    <dialog ref={ref} className="modal" aria-labelledby={titleId} onClose={onClose}
      onClick={(e) => { if (e.target === ref.current) ref.current?.close(); }}>
      <div className="modal__box">
        <header className="modal__head">
          <h2 id={titleId}>{title}</h2>
          <button type="button" className="btn btn--icon" aria-label={t("ui.close")} onClick={() => ref.current?.close()}><Close size={20} aria-hidden /></button>
        </header>
        <div className="modal__body">{children}</div>
        {footer && <footer className="modal__foot">{footer}</footer>}
      </div>
    </dialog>
  );
}
