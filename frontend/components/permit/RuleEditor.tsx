"use client";

import { useState } from "react";
import { optionLabel, optionsOf } from "@/lib/formEdit";
import type { FormDef, Rule } from "@/lib/forms";

type Value = string | number | boolean;
type Parsed = { field: string; values: Value[] };
const isVar = (x: unknown): x is { var: string } => !!x && typeof x === "object" && Object.keys(x).length === 1 && typeof (x as { var?: unknown }).var === "string";
const isValue = (x: unknown): x is Value => ["string", "number", "boolean"].includes(typeof x);

/** The three shapes the editor can show: "field is x", "field is one of x, y", "field includes x". Anything else is a custom rule. */
export function parseRule(rule: Rule | undefined): Parsed | null {
  if (!rule || typeof rule !== "object" || Object.keys(rule).length !== 1) return null;
  const eq = (rule as { "=="?: unknown })["=="], among = (rule as { in?: unknown }).in;
  if (Array.isArray(eq) && eq.length === 2 && isVar(eq[0]) && isValue(eq[1])) return { field: eq[0].var, values: [eq[1]] };
  if (Array.isArray(among) && among.length === 2) {
    const [a, b] = among;
    if (isVar(a) && Array.isArray(b) && b.length > 0 && b.every(isValue)) return { field: a.var, values: b };
    if (isValue(a) && isVar(b)) return { field: b.var, values: [a] };
  }
  return null;
}

/** What a person typed as the value: numbers are numbers, anything else is text. */
const typed = (text: string, numeric: boolean): Value => (numeric && text.trim() !== "" && !Number.isNaN(Number(text)) ? Number(text) : text);

function build(form: FormDef, field: string, values: Value[]): Rule {
  const type = form.schema.properties[field]?.type;
  if (type === "array") return { in: [values[0], { var: field }] };
  return values.length > 1 ? { in: [{ var: field }, values] } : { "==": [{ var: field }, values[0]] };
}
function firstValue(form: FormDef, field: string): Value {
  const spec = form.schema.properties[field];
  if (!spec || spec.type === "boolean") return true;
  return optionsOf(spec)[0] ?? (spec.type === "number" || spec.type === "integer" ? 0 : "");
}

function Raw({ rule, disabled, onChange }: { rule: Rule | undefined; disabled: boolean; onChange: (rule: Rule) => void }) {
  const [text, setText] = useState(() => JSON.stringify(rule ?? true));
  const [bad, setBad] = useState("");
  return (
    <>
      <textarea className="textarea mono" rows={2} disabled={disabled} value={text} aria-label="Condition as JSONLogic" aria-invalid={!!bad}
        onChange={(e) => {
          setText(e.target.value);
          try {
            const parsed = JSON.parse(e.target.value);
            if (typeof parsed !== "boolean" && (typeof parsed !== "object" || parsed === null || Array.isArray(parsed))) throw new Error("A rule is an object, or true or false.");
            setBad(""); onChange(parsed);
          } catch (err) { setBad((err as Error).message); }
        }} />
      {bad && <div className="helper" style={{ color: "var(--red-ink)" }}>{bad}</div>}
    </>
  );
}

/** A condition over earlier answers, picked from the questions themselves. `always` and `never` are the two fixed settings and their words. */
export default function RuleEditor({ form, fields, rule, disabled, name, always, never, when, onChange }: {
  form: FormDef; fields: string[]; rule: Rule | undefined; disabled: boolean; name: string;
  always: { label: string; value: Rule | undefined }; never?: { label: string }; when: string; onChange: (rule: Rule | undefined) => void;
}) {
  const parsed = parseRule(rule);
  const fixed = rule === undefined || rule === true ? "always" : never && rule === false ? "never" : null;
  const [raw, setRaw] = useState(false);
  const mode = raw ? "custom" : fixed ?? (parsed ? "when" : "custom");
  const spec = parsed ? form.schema.properties[parsed.field] : undefined;
  const ui = parsed ? form.ui?.fields?.[parsed.field] : undefined;
  const label = (f: string) => form.schema.properties[f]?.title || f;
  const put = (field: string, values: Value[]) => onChange(build(form, field, values));
  const options = spec ? optionsOf(spec) : [];

  return (
    <div className="rule">
      <select className="select" disabled={disabled} value={mode} aria-label={name} onChange={(e) => {
        const m = e.target.value;
        setRaw(m === "custom");
        if (m === "always") onChange(always.value);
        else if (m === "never") onChange(false);
        else if (m === "when" && !parsed) put(fields[0], [firstValue(form, fields[0])]);
      }}>
        <option value="always">{always.label}</option>
        {never && <option value="never">{never.label}</option>}
        <option value="when" disabled={fields.length === 0 && !parsed}>{when}</option>
        <option value="custom">Custom rule (advanced)</option>
      </select>
      {mode === "when" && parsed && (
        <div className="rule__when">
          <select className="select" disabled={disabled} value={parsed.field} aria-label={`${name}: question`} onChange={(e) => put(e.target.value, [firstValue(form, e.target.value)])}>
            {!fields.includes(parsed.field) && <option value={parsed.field}>{label(parsed.field)} (not available here)</option>}
            {fields.map((f) => <option key={f} value={f}>{label(f)}</option>)}
          </select>
          <span className="rule__is">{spec?.type === "array" ? "includes" : "is"}</span>
          {spec?.type === "boolean" ? (
            <select className="select" disabled={disabled} value={String(parsed.values[0])} aria-label={`${name}: answer`} onChange={(e) => put(parsed.field, [e.target.value === "true"])}>
              <option value="true">Yes</option>
              <option value="false">No</option>
            </select>
          ) : spec?.type === "array" ? (
            <select className="select" disabled={disabled} value={String(parsed.values[0])} aria-label={`${name}: answer`} onChange={(e) => put(parsed.field, [e.target.value])}>
              {options.map((o) => <option key={o} value={o}>{optionLabel(ui, o)}</option>)}
            </select>
          ) : options.length ? (
            <div className="rule__options" role="group" aria-label={`${name}: any of these answers`}>
              {options.map((o) => {
                const on = parsed.values.includes(o);
                return (
                  <button type="button" key={o} className="rule__option" aria-pressed={on} disabled={disabled || (on && parsed.values.length === 1)}
                    onClick={() => put(parsed.field, on ? parsed.values.filter((v) => v !== o) : options.filter((x) => x === o || parsed.values.includes(x)))}>{optionLabel(ui, o)}</button>
                );
              })}
            </div>
          ) : (
            <input className="input" disabled={disabled} value={String(parsed.values[0])} aria-label={`${name}: answer`}
              onChange={(e) => put(parsed.field, [typed(e.target.value, spec?.type === "number" || spec?.type === "integer")])} />
          )}
        </div>
      )}
      {mode === "custom" && <Raw rule={rule} disabled={disabled} onChange={onChange} />}
    </div>
  );
}
