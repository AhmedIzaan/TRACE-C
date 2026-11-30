"use client";

import { useId, useState, type ReactNode } from "react";
import { t } from "@/lib/i18n";

/** A password input with a Show / Hide button, and room beside the label for a link ("Forgot password?"). */
export default function PasswordField({ label, value, onChange, autoComplete, minLength, autoFocus, aside }: {
  label: string; value: string; onChange: (v: string) => void; autoComplete: "current-password" | "new-password"; minLength?: number; autoFocus?: boolean; aside?: ReactNode;
}) {
  const [shown, setShown] = useState(false);
  const id = useId();
  return (
    <div className="field">
      <div className="field__row">
        <label className="field__label" htmlFor={id}>{label}</label>
        {aside}
      </div>
      <div className="pwfield">
        <input id={id} className="input" type={shown ? "text" : "password"} autoComplete={autoComplete} required minLength={minLength} autoFocus={autoFocus}
          value={value} onChange={(e) => onChange(e.target.value)} />
        <button type="button" className="pwfield__toggle" aria-pressed={shown} aria-label={t("password.show.label")} onClick={() => setShown((s) => !s)}>
          {shown ? t("password.hide") : t("password.show")}
        </button>
      </div>
    </div>
  );
}
