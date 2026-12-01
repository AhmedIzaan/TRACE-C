"use client";

import { useState } from "react";

/** A JSON editor for the cases the builder does not cover: invalid text stays in the box with its error and is not applied. */
export default function JsonEditor({ value, disabled, label, onChange }: { value: unknown; disabled: boolean; label: string; onChange: (value: Record<string, unknown>) => void }) {
  const [text, setText] = useState(() => JSON.stringify(value, null, 2));
  const [bad, setBad] = useState("");
  return (
    <label className="field">
      <span className="field__label">{label}</span>
      <textarea className="textarea mono json" rows={24} spellCheck={false} disabled={disabled} value={text} aria-invalid={!!bad}
        onChange={(e) => {
          setText(e.target.value);
          try {
            const parsed = JSON.parse(e.target.value);
            if (typeof parsed !== "object" || parsed === null || Array.isArray(parsed)) throw new Error("This must be a JSON object.");
            setBad("");
            onChange(parsed);
          } catch (err) { setBad((err as Error).message); }
        }} />
      {bad ? <span className="helper" style={{ color: "var(--red-ink)" }}>Not applied: {bad}</span> : <span className="helper">Applied as you type. Save draft checks it.</span>}
    </label>
  );
}
