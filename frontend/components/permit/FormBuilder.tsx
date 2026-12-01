"use client";

import { useId, useState } from "react";
import { Add, ArrowDown, ArrowUp, ChevronDown, Close, TrashCan } from "@/components/icons";
import RuleEditor, { parseRule } from "@/components/permit/RuleEditor";
import { Checkbox, Notice } from "@/components/ui";
import {
  addChild, addField, addSection, blocksOf, changeType, earlier, FIELD_TYPES, isRequired, moveField, moveToBlock, newName, optionLabel, optionsOf,
  removeField, ruleVars, setOptions, setRequired, setSpec, setUi, specAt, titleOf, typeOf, uiAt, usedBy, withBlocks, type Block, type FieldType,
} from "@/lib/formEdit";
import { plural } from "@/lib/format";
import type { FormDef, Rule } from "@/lib/forms";

type Doc = { label: string; required_if: Rule };
type Shared = { form: FormDef; documents: Doc[]; disabled: boolean; open: string; setOpen: (path: string) => void; onChange: (form: FormDef) => void };

/** The permit type's application form, built question by question: sections, and in each its questions with what kind of answer they
 *  take, whether they must be answered and when they appear. */
export default function FormBuilder({ form, documents, disabled, onChange }: { form: FormDef; documents: Doc[]; disabled: boolean; onChange: (form: FormDef) => void }) {
  const [open, setOpen] = useState("");
  const [adding, setAdding] = useState<number | "section" | null>(null);
  const blocks = blocksOf(form);
  const sectioned = blocks.some((b) => b.title !== null);
  const shared: Shared = { form, documents, disabled, open, setOpen, onChange };
  const editBlock = (i: number, change: Partial<Block>) => onChange(withBlocks(form, blocks.map((b, j) => (j === i ? { ...b, ...change } : b))));
  const moveBlock = (i: number, by: number) => { const next = [...blocks]; [next[i], next[i + by]] = [next[i + by], next[i]]; onChange(withBlocks(form, next)); };
  // Removing a section keeps its questions: they join the ones outside any section.
  const dropBlock = (i: number) => {
    const loose = blocks[i].fields;
    const rest = blocks.filter((_, j) => j !== i);
    if (!loose.length) return onChange(withBlocks(form, rest));
    const at = rest.findIndex((b) => b.title === null);
    onChange(withBlocks(form, at < 0 ? [...rest, { title: null, fields: loose }] : rest.map((b, j) => (j === at ? { ...b, fields: [...b.fields, ...loose] } : b))));
  };

  return (
    <div className="fb">
      {blocks.map((b, i) => (
        <div key={i} className="fb__section" role="group" aria-label={b.title === null ? "Questions outside a section" : b.title || "Section without a title"}>
          {b.title === null ? (
            <h3 className="fb__loose">{sectioned ? "Not in a section" : "Questions"}</h3>
          ) : (
            <div className="fb__head">
              <div className="fb__names">
                <input className="input fb__title" aria-label="Section title" placeholder="Section title" disabled={disabled} value={b.title} maxLength={200} aria-invalid={!b.title || undefined}
                  onChange={(e) => editBlock(i, { title: e.target.value })} />
                <input className="input fb__desc" aria-label={`Description of ${b.title || "the section"}`} placeholder="Short description (optional)" disabled={disabled} value={b.description ?? ""} maxLength={1000}
                  onChange={(e) => editBlock(i, { description: e.target.value })} />
              </div>
              {!disabled && (
                <div className="fb__tools">
                  <button type="button" className="btn btn--icon" aria-label={`Move section ${b.title} up`} disabled={i === 0} onClick={() => moveBlock(i, -1)}><ArrowUp size={16} aria-hidden /></button>
                  <button type="button" className="btn btn--icon" aria-label={`Move section ${b.title} down`} disabled={!blocks[i + 1] || blocks[i + 1].title === null} onClick={() => moveBlock(i, 1)}><ArrowDown size={16} aria-hidden /></button>
                  <button type="button" className="btn btn--icon" aria-label={`Remove section ${b.title}, keeping its questions`} title="Remove the section, keep its questions" onClick={() => dropBlock(i)}><Close size={16} aria-hidden /></button>
                </div>
              )}
            </div>
          )}
          {b.title !== null && b.fields.length === 0 && <p className="fb__warn">Add a question or remove this section: an empty section cannot be saved.</p>}
          <ol className="fb__list">
            {b.fields.map((name, j) => (
              <Question key={name} {...shared} path={name} block={i} first={i === 0 && j === 0} last={i === blocks.length - 1 && j === b.fields.length - 1} />
            ))}
          </ol>
          {!disabled && (adding === i
            ? <AddForm submit="Add question" onCancel={() => setAdding(null)} onAdd={(label, type) => { const made = addField(form, i, label, type); onChange(made.form); setOpen(made.name); setAdding(null); }} />
            : <button type="button" className="fb__add" onClick={() => setAdding(i)}><Add size={16} aria-hidden /> Add a question{b.title ? ` to ${b.title}` : ""}</button>)}
        </div>
      ))}
      {!disabled && (adding === "section"
        ? <AddForm submit="Add section" withSection onCancel={() => setAdding(null)} onAdd={(label, type, title) => { const made = addSection(form, title, label, type); onChange(made.form); setOpen(made.name); setAdding(null); }} />
        : <button type="button" className="btn btn--tertiary fb__newsection" onClick={() => setAdding("section")}>Add a section <Add size={16} aria-hidden /></button>)}
    </div>
  );
}

function AddForm({ submit, withSection, onAdd, onCancel }: { submit: string; withSection?: boolean; onAdd: (label: string, type: FieldType, section: string) => void; onCancel: () => void }) {
  const [section, setSection] = useState("");
  const [label, setLabel] = useState("");
  const [type, setType] = useState<FieldType>("short");
  const ready = !!label.trim() && (!withSection || !!section.trim());
  const go = () => { if (ready) onAdd(label.trim(), type, section.trim()); };
  const enter = (e: React.KeyboardEvent) => { if (e.key === "Enter") { e.preventDefault(); go(); } };
  return (
    <div className="fb__new">
      {withSection && <label className="field"><span className="field__label">Section title</span><input className="input" autoFocus maxLength={200} value={section} onKeyDown={enter} onChange={(e) => setSection(e.target.value)} /></label>}
      <div className="fb__pair">
        <label className="field"><span className="field__label">{withSection ? "Its first question" : "Question"}</span><input className="input" autoFocus={!withSection} maxLength={300} value={label} onKeyDown={enter} onChange={(e) => setLabel(e.target.value)} /></label>
        <label className="field"><span className="field__label">Answer</span>
          <select className="select" value={type} onChange={(e) => setType(e.target.value as FieldType)}>{Object.entries(FIELD_TYPES).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select></label>
      </div>
      <div className="fb__actions">
        <button type="button" className="btn btn--primary btn--sm" disabled={!ready} onClick={go}>{submit}</button>
        <button type="button" className="btn btn--ghost btn--sm" onClick={onCancel}>Cancel</button>
      </div>
    </div>
  );
}

function Question({ path, block, first, last, ...s }: Shared & { path: string; block: number | null; first: boolean; last: boolean }) {
  const { form, documents, disabled, open, setOpen, onChange } = s;
  const id = useId();
  const spec = specAt(form, path);
  const [refused, setRefused] = useState("");
  const [adding, setAdding] = useState(false);
  if (!spec) return null;
  const ui = uiAt(form, path), type = typeOf(spec, ui);
  const [top, child] = path.split("/");
  const expanded = open === path || (child === undefined && open.startsWith(`${path}/`));
  const required = isRequired(form, path);
  const before = earlier(form, path);
  const late = [...ruleVars(ui.show_if)].filter((v) => !before.includes(v));
  const parsed = parseRule(ui.show_if);
  const shownWhen = ui.show_if === undefined ? "" : parsed
    ? `Shown when ${titleOf(form, parsed.field)} ${form.schema.properties[parsed.field]?.type === "array" ? "includes" : "is"} ${parsed.values.map((v) => (v === true ? "Yes" : v === false ? "No" : optionLabel(form.ui?.fields?.[parsed.field], String(v)))).join(" or ")}`
    : "Shown under a custom rule";
  const label = titleOf(form, path);
  // Taking away a question or an option that a condition reads would break the condition: say which, and leave it.
  const remove = () => {
    const users = child === undefined ? usedBy(form, documents, top) : [];
    if (users.length) return setRefused(`Used by the condition of ${users.join(", ")}. Change that first.`);
    if (window.confirm(`Remove the question "${label}"?`)) { onChange(removeField(form, path)); setOpen(child === undefined ? "" : top); }
  };
  const kids = Object.keys(spec.properties ?? {});
  const widgets = type === "choice" ? [["select", "A drop-down list"], ["radio", "Buttons, all visible"]] : type === "yesno" ? [["checkbox", "A tick box"], ["radio", "Yes and No buttons"], ["toggle", "A switch"]] : null;

  return (
    <li className="fb__q" data-open={expanded || undefined}>
      <button type="button" className="fb__row" aria-expanded={expanded} aria-controls={id} onClick={() => { setRefused(""); setOpen(expanded ? (child === undefined ? "" : top) : path); }}>
        <span className="fb__rowtext">
          <span className="fb__label">{label}</span>
          <span className="fb__meta">{[FIELD_TYPES[type], type === "group" ? plural(kids.length, "question") : required ? "Required" : "Optional", shownWhen].filter(Boolean).join(" · ")}</span>
          {late.length > 0 && <span className="fb__warn">Its condition reads a question that is not before it. Move it down or change the condition.</span>}
        </span>
        <ChevronDown size={16} aria-hidden />
      </button>
      {expanded && (
        <div className="fb__edit" id={id}>
          <div className="fb__pair">
            <label className="field"><span className="field__label">{type === "group" ? "Group title" : "Question"}</span>
              <input className="input" disabled={disabled} maxLength={300} value={spec.title ?? ""} onChange={(e) => onChange(setSpec(form, path, { ...spec, title: e.target.value }))} /></label>
            {type !== "group" && (
              <label className="field"><span className="field__label">Answer</span>
                <select className="select" disabled={disabled} value={type} onChange={(e) => {
                  const users = child === undefined ? usedBy(form, documents, top) : [];
                  if (users.length) return setRefused(`Used by the condition of ${users.join(", ")}. Change that before changing the kind of answer.`);
                  setRefused(""); onChange(changeType(form, path, e.target.value as FieldType));
                }}>{Object.entries(FIELD_TYPES).filter(([k]) => k !== "group").map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select></label>
            )}
          </div>
          <label className="field"><span className="field__label">Help under the question (optional)</span>
            <input className="input" disabled={disabled} maxLength={500} value={ui.help ?? spec.description ?? ""}
              onChange={(e) => onChange(spec.description !== undefined && ui.help === undefined ? setSpec(form, path, { ...spec, description: e.target.value || undefined }) : setUi(form, path, { help: e.target.value }))} /></label>

          {(type === "choice" || type === "choices") && (
            <Options {...s} path={path} onRefuse={setRefused} />
          )}
          {type === "number" && (
            <div className="fb__pair fb__pair--three">
              {(["minimum", "maximum"] as const).map((k) => (
                <label className="field" key={k}><span className="field__label">{k === "minimum" ? "Smallest (optional)" : "Largest (optional)"}</span>
                  <input className="input" type="number" disabled={disabled} value={spec[k] ?? ""} onChange={(e) => { const next = { ...spec }; if (e.target.value === "") delete next[k]; else next[k] = Number(e.target.value); onChange(setSpec(form, path, next)); }} /></label>
              ))}
              <Checkbox label="Whole numbers only" checked={spec.type === "integer"} disabled={disabled} onChange={() => onChange(setSpec(form, path, { ...spec, type: spec.type === "integer" ? "number" : "integer" }))} />
            </div>
          )}
          {widgets && (
            <label className="field fb__narrow"><span className="field__label">Shown as</span>
              <select className="select" disabled={disabled} value={ui.widget ?? widgets[0][0]} onChange={(e) => onChange(setUi(form, path, { widget: e.target.value === widgets[0][0] ? undefined : e.target.value }))}>
                {widgets.map(([k, v]) => <option key={k} value={k}>{v}</option>)}
              </select></label>
          )}
          {type !== "group" && <Checkbox label="Must be answered" checked={required} disabled={disabled} onChange={() => onChange(setRequired(form, path, !required))} />}
          <div className="field"><span className="field__label">When it appears</span>
            <RuleEditor form={form} fields={before} rule={ui.show_if} disabled={disabled} name={`When ${label} appears`} always={{ label: "Always", value: undefined }} when="Only when an earlier answer…"
              onChange={(rule) => onChange(setUi(form, path, { show_if: rule }))} />
          </div>

          {type === "group" && (
            <div className="fb__group">
              <ol className="fb__list">{kids.map((k, j) => <Question key={k} {...s} path={`${path}/${k}`} block={null} first={j === 0} last={j === kids.length - 1} />)}</ol>
              {!disabled && (adding
                ? <AddForm submit="Add question" onCancel={() => setAdding(false)} onAdd={(text, t) => { const made = addChild(form, path, text, t === "group" ? "short" : t); onChange(made.form); setOpen(made.name); setAdding(false); }} />
                : <button type="button" className="fb__add" onClick={() => setAdding(true)}><Add size={16} aria-hidden /> Add a question to this group</button>)}
            </div>
          )}

          {refused && <Notice tone="yellow" title="Not changed">{refused}</Notice>}
          {!disabled && (
            <div className="fb__foot">
              {block !== null && (
                <>
                  <button type="button" className="btn btn--ghost btn--sm" disabled={first} onClick={() => onChange(moveField(form, path, -1))}><ArrowUp size={16} aria-hidden /> Move up</button>
                  <button type="button" className="btn btn--ghost btn--sm" disabled={last} onClick={() => onChange(moveField(form, path, 1))}><ArrowDown size={16} aria-hidden /> Move down</button>
                  {blocksOf(form).length > 1 && (
                    <label className="fb__move"><span>Section</span>
                      <select className="select" value={block} onChange={(e) => onChange(moveToBlock(form, path, Number(e.target.value)))}>
                        {blocksOf(form).map((b, i) => <option key={i} value={i}>{b.title === null ? "Not in a section" : b.title || "Untitled"}</option>)}
                      </select></label>
                  )}
                </>
              )}
              <button type="button" className="btn btn--ghost btn--sm fb__remove" onClick={remove}><TrashCan size={16} aria-hidden /> Remove</button>
            </div>
          )}
          <p className="fb__key">Stored as <code>{path}</code></p>
        </div>
      )}
    </li>
  );
}

function Options({ form, documents, disabled, onChange, path, onRefuse }: Shared & { path: string; onRefuse: (message: string) => void }) {
  const spec = specAt(form, path)!, ui = uiAt(form, path), options = optionsOf(spec);
  const [text, setText] = useState("");
  const labels = Object.fromEntries(options.map((o) => [o, optionLabel(ui, o)]));
  const add = () => {
    if (!text.trim()) return;
    const value = newName(text.trim(), options, "option");
    onChange(setOptions(form, path, [...options, value], { ...ui.labels, [value]: text.trim() }));
    setText("");
  };
  const move = (i: number, by: number) => { const next = [...options]; [next[i], next[i + by]] = [next[i + by], next[i]]; onChange(setOptions(form, path, next, { ...ui.labels })); };
  const drop = (o: string) => {
    const users = path.includes("/") ? [] : usedBy(form, documents, path, o);
    if (users.length) return onRefuse(`"${labels[o]}" is used by the condition of ${users.join(", ")}. Change that first.`);
    onRefuse(""); onChange(setOptions(form, path, options.filter((x) => x !== o), { ...ui.labels }));
  };
  return (
    <fieldset className="fb__options">
      <legend className="field__label">Options</legend>
      <ol>
        {options.map((o, i) => (
          <li key={o}>
            <input className="input" disabled={disabled} maxLength={200} aria-label={`Option ${i + 1}`} value={ui.labels?.[o] ?? labels[o]}
              onChange={(e) => onChange(setOptions(form, path, options, { ...ui.labels, [o]: e.target.value || o }))} />
            {!disabled && (
              <>
                <button type="button" className="btn btn--icon" aria-label={`Move ${labels[o]} up`} disabled={i === 0} onClick={() => move(i, -1)}><ArrowUp size={16} aria-hidden /></button>
                <button type="button" className="btn btn--icon" aria-label={`Move ${labels[o]} down`} disabled={i === options.length - 1} onClick={() => move(i, 1)}><ArrowDown size={16} aria-hidden /></button>
                <button type="button" className="btn btn--icon" aria-label={`Remove ${labels[o]}`} disabled={options.length === 1} onClick={() => drop(o)}><TrashCan size={16} aria-hidden /></button>
              </>
            )}
          </li>
        ))}
      </ol>
      {!disabled && (
        <div className="fb__addoption">
          <input className="input" aria-label="New option" placeholder="New option" maxLength={200} value={text} onChange={(e) => setText(e.target.value)}
            onKeyDown={(e) => { if (e.key === "Enter") { e.preventDefault(); add(); } }} />
          <button type="button" className="btn btn--tertiary btn--sm" disabled={!text.trim()} onClick={add}>Add option</button>
        </div>
      )}
    </fieldset>
  );
}
