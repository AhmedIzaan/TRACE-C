"use client";

// The one renderer for a permit type's application form (T2.2; D2): reads {schema, ui} (the subset in docs/ARCHITECTURE.md §7a),
// shows the sections and fields that are on screen for the current answers, and shows errors under the field they belong to, with
// a summary at the top that links to each field. It validates nothing itself: the page passes `errors` (lib/forms.ts, the server's
// answer, or both). Used by the Form tab's preview now and by the application form (step 3).

import { ErrorFilled } from "@carbon/icons-react";
import { t } from "@/lib/i18n";
import { useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import {
  displayOrder, kindOf, layout, resolve, type Answers, type FieldSpec, type FieldUi, type FormDef, type FormError,
} from "@/lib/forms";

type Props = {
  form: FormDef;
  answers: Answers;
  onChange: (answers: Answers) => void;
  errors?: FormError[];
  disabled?: boolean;
  /** Prefix of the element ids; needed when two forms are on one page. */
  prefix?: string;
  /** Change this number to move focus to the error summary (after "Submit" or "Check"). */
  focusSummary?: number;
};

const isObj = (v: unknown): v is Record<string, unknown> => typeof v === "object" && v !== null && !Array.isArray(v);
const NUMBER = /^-?(\d+\.?\d*|\.\d+)$/;
/** A typed number is stored as a number; text that is not a number is stored as it is, so the rules can say so. */
const parseNumber = (text: string): number | string | undefined => (text.trim() === "" ? undefined : NUMBER.test(text.trim()) ? Number(text) : text);
const slug = (path: string) => path.replace(/[^A-Za-z0-9_-]/g, "-");

function NumberBox({ id, value, integer, placeholder, disabled, describedBy, invalid, onChange }: {
  id: string; value: unknown; integer: boolean; placeholder?: string; disabled?: boolean; describedBy?: string; invalid: boolean;
  onChange: (v: number | string | undefined) => void;
}) {
  // The text being typed ("1." on the way to "1.5") is kept here; the answer follows it.
  const shown = typeof value === "number" ? String(value) : typeof value === "string" ? value : "";
  const [text, setText] = useState(shown);
  useEffect(() => { if (parseNumber(text) !== (value === "" ? undefined : value)) setText(shown); }, [value]); // eslint-disable-line react-hooks/exhaustive-deps
  return (
    <input id={id} className="input" type="text" inputMode={integer ? "numeric" : "decimal"} autoComplete="off" value={text} placeholder={placeholder}
      disabled={disabled} aria-describedby={describedBy} aria-invalid={invalid || undefined}
      onChange={(e) => { setText(e.target.value); onChange(parseNumber(e.target.value)); }} />
  );
}

export default function FormRenderer({ form, answers, onChange, errors = [], disabled, prefix = "f", focusSummary }: Props) {
  const summaryRef = useRef<HTMLDivElement>(null);
  const view = useMemo(() => {
    try {
      const { shown } = resolve(form, answers);
      return { sections: layout(form), shown: new Set(shown), order: displayOrder(form), problem: "" };
    } catch (e) {
      return { sections: [], shown: new Set<string>(), order: [] as string[], problem: (e as Error).message };
    }
  }, [form, answers]);

  // An error belongs to the field with the longest matching path ("tags/1" belongs to "tags").
  const keyOf = (path: string) => {
    const parts = path.split("/");
    while (parts.length) { const cand = parts.join("/"); if (view.shown.has(cand)) return cand; parts.pop(); }
    return "";
  };
  const byField = new Map<string, string>();
  for (const e of errors) { const k = keyOf(e.path); if (!byField.has(k)) byField.set(k, e.message); }

  useEffect(() => { if (focusSummary) summaryRef.current?.focus(); }, [focusSummary]);

  const props = form.schema?.properties ?? {};
  const required = new Set(form.schema?.required ?? []);
  const hints = (path: string): FieldUi => form.ui?.fields?.[path.replace("/", ".")] ?? {};
  const specOf = (path: string): FieldSpec | undefined => { const [a, b] = path.split("/"); return b === undefined ? props[a] : props[a]?.properties?.[b]; };
  const idOf = (path: string) => `${prefix}-${slug(path)}`;
  const label = (path: string) => specOf(path)?.title ?? path.split("/").pop() ?? path;

  function read(path: string): unknown {
    const [a, b] = path.split("/");
    return b === undefined ? answers[a] : isObj(answers[a]) ? (answers[a] as Answers)[b] : undefined;
  }
  function write(path: string, v: unknown) {
    const [a, b] = path.split("/");
    const gone = v === undefined || v === "" || (Array.isArray(v) && v.length === 0);
    const next: Answers = { ...answers };
    if (b === undefined) { if (gone) delete next[a]; else next[a] = v; }
    else {
      const group: Answers = { ...(isObj(next[a]) ? (next[a] as Answers) : {}) };
      if (gone) delete group[b]; else group[b] = v;
      if (Object.keys(group).length) next[a] = group; else delete next[a];
    }
    onChange(next);
  }

  function focusField(path: string, e: React.MouseEvent) {
    e.preventDefault();
    const el = document.getElementById(idOf(path));
    el?.scrollIntoView({ block: "center" });
    el?.focus();
  }

  const optionText = (path: string, option: string) => hints(path).labels?.[option] ?? option.replace(/_/g, " ").replace(/^./, (c) => c.toUpperCase());

  function control(path: string, spec: FieldSpec, title: ReactNode, describedBy: string | undefined, invalid: boolean): ReactNode {
    const id = idOf(path), ui = hints(path), v = read(path), kind = kindOf(spec);
    const common = { id, disabled, "aria-describedby": describedBy, "aria-invalid": invalid || undefined } as const;
    switch (kind) {
      case "text":
        return ui.widget === "textarea"
          ? <textarea {...common} className="textarea" rows={4} value={typeof v === "string" ? v : ""} placeholder={ui.placeholder} onChange={(e) => write(path, e.target.value)} />
          : <input {...common} className="input" type="text" inputMode={spec.format === "email" ? "email" : undefined} autoComplete="off" value={typeof v === "string" ? v : ""} placeholder={ui.placeholder} onChange={(e) => write(path, e.target.value)} />;
      case "date":
        return <input {...common} className="input" type="date" value={typeof v === "string" ? v : ""} onChange={(e) => write(path, e.target.value)} />;
      case "number":
        return <NumberBox id={id} value={v} integer={spec.type === "integer"} placeholder={ui.placeholder} disabled={disabled} describedBy={describedBy} invalid={invalid} onChange={(n) => write(path, n)} />;
      case "enum": {
        const options = spec.enum ?? [];
        if (ui.widget === "radio") return <OptionList path={path} id={id} type="radio" options={options} text={(o) => optionText(path, o)} chosen={typeof v === "string" ? [v] : []} disabled={disabled} onPick={(o) => write(path, o)} />;
        return (
          <select {...common} className="select" value={typeof v === "string" ? v : ""} onChange={(e) => write(path, e.target.value)}>
            <option value="">{ui.placeholder ?? t("form.choose")}</option>
            {options.map((o) => <option key={o} value={o}>{optionText(path, o)}</option>)}
          </select>
        );
      }
      case "choices": {
        const chosen = Array.isArray(v) ? v.filter((x): x is string => typeof x === "string") : [];
        const options = spec.items?.enum ?? [];
        return <OptionList path={path} id={id} type="checkbox" options={options} text={(o) => optionText(path, o)} chosen={chosen} disabled={disabled}
          onPick={(o) => { const next = chosen.includes(o) ? chosen.filter((c) => c !== o) : [...chosen, o]; write(path, options.filter((c) => next.includes(c))); }} />;
      }
      case "boolean": {
        if (ui.widget === "toggle") {
          return (
            <button {...common} type="button" role="switch" aria-checked={v === true} className="switch" onClick={() => write(path, v !== true)}>
              <span className="switch__track" aria-hidden><span className="switch__knob" /></span>
              <span>{v === true ? t("common.yes") : t("common.no")}</span>
            </button>
          );
        }
        if (ui.widget === "radio") {
          return <OptionList path={path} id={id} type="radio" options={["yes", "no"]} text={(o) => (o === "yes" ? t("common.yes") : t("common.no"))} chosen={v === true ? ["yes"] : v === false ? ["no"] : []} disabled={disabled} onPick={(o) => write(path, o === "yes")} />;
        }
        return (
          <label className="check">
            <input {...common} type="checkbox" checked={v === true} onChange={(e) => write(path, e.target.checked)} />
            <span className="check__box" aria-hidden><svg viewBox="0 0 16 16" width="16" height="16"><path d="M3.5 8.4 6.6 11.5 12.5 4.8" /></svg></span>
            <span className="check__label">{title}</span>
          </label>
        );
      }
      default:
        return null;
    }
  }

  function field(path: string): ReactNode {
    const spec = specOf(path);
    if (!spec || !view.shown.has(path)) return null;
    const [a, b] = path.split("/");
    if (spec.type === "object") {
      const err = byField.get(path);
      return (
        <fieldset key={path} className="fr-group" aria-describedby={err ? `${idOf(path)}-err` : undefined}>
          <legend className="fr-group__title">{label(path)}</legend>
          {spec.description && <p className="helper">{spec.description}</p>}
          {err && <FieldError id={`${idOf(path)}-err`} message={err} />}
          <div className="fr-fields">{Object.keys(spec.properties ?? {}).map((c) => field(`${path}/${c}`))}</div>
        </fieldset>
      );
    }
    const ui = hints(path), kind = kindOf(spec), id = idOf(path);
    const err = byField.get(path);
    const help = ui.help ?? spec.description;
    const isRequired = b === undefined ? required.has(a) : (props[a].required ?? []).includes(b);
    const describedBy = [help ? `${id}-help` : "", err ? `${id}-err` : ""].filter(Boolean).join(" ") || undefined;
    const groupLike = kind === "choices" || (kind === "enum" && ui.widget === "radio") || (kind === "boolean" && ui.widget === "radio");
    const title = <>{label(path)}{!isRequired && <span className="fr-optional"> {t("edit.review.optional")}</span>}</>;
    const body = (
      <>
        {help && <div id={`${id}-help`} className="helper">{help}</div>}
        {control(path, spec, title, describedBy, !!err)}
        {err && <FieldError id={`${id}-err`} message={err} />}
      </>
    );
    return groupLike ? (
      <fieldset key={path} className={`field fr-field${err ? " field--invalid" : ""}`} aria-describedby={describedBy}>
        <legend className="field__label">{title}</legend>
        {body}
      </fieldset>
    ) : (
      <div key={path} className={`field fr-field${err ? " field--invalid" : ""}`}>
        {kind === "boolean" && ui.widget !== "toggle" ? null : <label className="field__label" htmlFor={id}>{title}</label>}
        {body}
      </div>
    );
  }

  const summary = [...byField.entries()];
  return (
    <div className="fr">
      {view.problem && (
        <div className="notice notice--yellow" role="status"><div className="notice__body"><strong>{t("form.cannot")}</strong><div>{view.problem}</div></div></div>
      )}
      {summary.length > 0 && (
        <div ref={summaryRef} tabIndex={-1} className="notice notice--red fr-summary" role="alert" aria-labelledby={`${prefix}-summary-title`}>
          <ErrorFilled size={20} aria-hidden />
          <div className="notice__body">
            <strong id={`${prefix}-summary-title`}>{summary.length === 1 ? t("form.problems.one") : t("form.problems.many", { n: summary.length })}</strong>
            <ul className="problems">
              {summary.map(([path, message]) => (
                <li key={path}>
                  {path ? <a href={`#${idOf(path)}`} onClick={(e) => focusField(path, e)}>{label(path)}</a> : <span>{t("form.whole")}</span>}: {message}
                </li>
              ))}
            </ul>
          </div>
        </div>
      )}
      {view.sections.map((s, i) => (
        <section key={i} className="fr-section" aria-labelledby={s.title ? `${prefix}-s${i}` : undefined}>
          {s.title && <h3 id={`${prefix}-s${i}`} className="fr-section__title">{s.title}</h3>}
          {s.description && <p className="helper fr-section__desc">{s.description}</p>}
          <div className="fr-fields">{s.fields.map((name) => field(name))}</div>
        </section>
      ))}
      {!view.problem && view.sections.length === 0 && <p className="helper">{t("form.empty")}</p>}
    </div>
  );
}

function FieldError({ id, message }: { id: string; message: string }) {
  return <div id={id} className="field__error"><ErrorFilled size={16} aria-hidden /><span>{message}</span></div>;
}

/** Radio buttons or checkboxes for a list of options. The first option carries the field's id (the error summary links to it). */
function OptionList({ path, id, type, options, text, chosen, disabled, onPick }: {
  path: string; id: string; type: "radio" | "checkbox"; options: string[]; text: (option: string) => string; chosen: string[]; disabled?: boolean; onPick: (option: string) => void;
}) {
  return (
    <div className="fr-options" role={type === "radio" ? "radiogroup" : "group"}>
      {options.map((o, i) => (
        <label key={o} className={type === "radio" ? "radio" : "check"}>
          <input id={i === 0 ? id : `${id}-${i}`} type={type} name={`${id}-set`} disabled={disabled} checked={chosen.includes(o)} value={o} data-path={path}
            onChange={() => onPick(o)} />
          <span className={type === "radio" ? "radio__dot" : "check__box"} aria-hidden>
            {type === "checkbox" && <svg viewBox="0 0 16 16" width="16" height="16"><path d="M3.5 8.4 6.6 11.5 12.5 4.8" /></svg>}
          </span>
          <span className="check__label">{text(o)}</span>
        </label>
      ))}
    </div>
  );
}
