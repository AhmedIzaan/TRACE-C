// Editing a permit type's form in the visual builder: pure changes to {schema, ui} (the subset in docs/ARCHITECTURE.md §7a).
// The server checks every saved form; these functions only keep the parts in step with each other.

import { displayOrder, type FieldSpec, type FieldUi, type FormDef, type Rule } from "@/lib/forms";

export type FieldType = "short" | "long" | "choice" | "choices" | "yesno" | "number" | "date" | "email" | "group";
export const FIELD_TYPES: Record<FieldType, string> = {
  short: "Short text", long: "Long text", choice: "Choose one", choices: "Choose several", yesno: "Yes or no", number: "Number", date: "Date", email: "Email", group: "Group of questions",
};
/** A section as the builder shows it. `title: null` is the questions that are in no section. */
export type Block = { title: string | null; description?: string | null; fields: string[] };

export function typeOf(spec: FieldSpec, ui?: FieldUi): FieldType {
  if (spec.type === "object") return "group";
  if (spec.type === "boolean") return "yesno";
  if (spec.type === "number" || spec.type === "integer") return "number";
  if (spec.type === "array") return "choices";
  if (spec.format === "date") return "date";
  if (spec.format === "email") return "email";
  if (spec.enum) return "choice";
  return ui?.widget === "textarea" ? "long" : "short";
}

export const optionsOf = (spec: FieldSpec): string[] => spec.enum ?? spec.items?.enum ?? [];
export const optionLabel = (ui: FieldUi | undefined, option: string) => ui?.labels?.[option] ?? option.replace(/_/g, " ").replace(/^./, (c) => c.toUpperCase());

const split = (path: string) => path.split("/") as [string, string?];
const uiKey = (path: string) => path.replace("/", ".");
export const specAt = (form: FormDef, path: string): FieldSpec | undefined => {
  const [a, b] = split(path);
  return b === undefined ? form.schema.properties[a] : form.schema.properties[a]?.properties?.[b];
};
export const uiAt = (form: FormDef, path: string): FieldUi => form.ui?.fields?.[uiKey(path)] ?? {};
export const titleOf = (form: FormDef, path: string) => specAt(form, path)?.title || split(path)[1] || path;

export function setSpec(form: FormDef, path: string, spec: FieldSpec): FormDef {
  const [a, b] = split(path), props = form.schema.properties;
  const next = b === undefined ? { ...props, [a]: spec } : { ...props, [a]: { ...props[a], properties: { ...props[a].properties, [b]: spec } } };
  return { ...form, schema: { ...form.schema, properties: next } };
}

/** Merge display hints into a field's entry; an undefined or empty value removes that hint. */
export function setUi(form: FormDef, path: string, patch: Partial<FieldUi>): FormDef {
  const key = uiKey(path);
  const entry: Record<string, unknown> = { ...form.ui?.fields?.[key], ...patch };
  for (const [k, v] of Object.entries(entry)) if (v === undefined || v === "" || (k === "labels" && Object.keys(v as object).length === 0)) delete entry[k];
  const fields = { ...form.ui?.fields };
  if (Object.keys(entry).length) fields[key] = entry as FieldUi; else delete fields[key];
  const ui = { ...form.ui, fields };
  if (!Object.keys(fields).length) delete (ui as { fields?: unknown }).fields;
  return { ...form, ui };
}

export function isRequired(form: FormDef, path: string): boolean {
  const [a, b] = split(path);
  return b === undefined ? !!form.schema.required?.includes(a) : !!form.schema.properties[a]?.required?.includes(b);
}
export function setRequired(form: FormDef, path: string, on: boolean): FormDef {
  const [a, b] = split(path);
  const change = (list: string[] | undefined, name: string) => (on ? [...(list ?? []).filter((x) => x !== name), name] : (list ?? []).filter((x) => x !== name));
  if (b === undefined) {
    const required = change(form.schema.required, a);
    const schema = { ...form.schema, required };
    if (!required.length) delete (schema as { required?: unknown }).required;
    return { ...form, schema };
  }
  const group = { ...form.schema.properties[a], required: change(form.schema.properties[a].required, b) };
  if (!group.required.length) delete (group as { required?: unknown }).required;
  return setSpec(form, a, group);
}

export function blocksOf(form: FormDef): Block[] {
  const sections = form.ui?.sections ?? [];
  const listed = new Set(sections.flatMap((s) => s.fields));
  let rest: string[] = [];
  try { rest = displayOrder(form).filter((n) => !listed.has(n)); } catch { /* a half-written form: nothing to list */ }
  const out: Block[] = sections.map((s) => ({ title: s.title, description: s.description ?? null, fields: [...s.fields] }));
  if (rest.length || !sections.length) out.push({ title: null, fields: rest });
  return out;
}

export function withBlocks(form: FormDef, blocks: Block[]): FormDef {
  const sections = blocks.filter((b) => b.title !== null).map((b) => ({ title: b.title as string, ...(b.description ? { description: b.description } : {}), fields: b.fields }));
  const rest = blocks.filter((b) => b.title === null).flatMap((b) => b.fields);
  const ui = { ...form.ui } as NonNullable<FormDef["ui"]>;
  if (sections.length) ui.sections = sections; else delete ui.sections;
  if (rest.length) ui.order = rest; else delete ui.order;
  return { ...form, ui };
}

/** One step up or down; past the end of a section a question goes into the neighbouring one. */
export function moveField(form: FormDef, name: string, by: -1 | 1): FormDef {
  const blocks = blocksOf(form).map((b) => ({ ...b, fields: [...b.fields] }));
  const i = blocks.findIndex((b) => b.fields.includes(name));
  const j = blocks[i].fields.indexOf(name), to = j + by;
  if (to >= 0 && to < blocks[i].fields.length) [blocks[i].fields[j], blocks[i].fields[to]] = [blocks[i].fields[to], blocks[i].fields[j]];
  else if (blocks[i + by]) {
    blocks[i].fields.splice(j, 1);
    if (by < 0) blocks[i + by].fields.push(name); else blocks[i + by].fields.unshift(name);
  }
  return withBlocks(form, blocks);
}
export function moveToBlock(form: FormDef, name: string, target: number): FormDef {
  const blocks = blocksOf(form).map((b) => ({ ...b, fields: b.fields.filter((f) => f !== name) }));
  blocks[target].fields.push(name);
  return withBlocks(form, blocks);
}

/** A new stored name from what a person typed: lower case, underscores, not one already taken. */
export function newName(label: string, taken: string[], fallback = "question"): string {
  const base = label.toLowerCase().replace(/[^a-z0-9]+/g, "_").replace(/^_+|_+$/g, "").replace(/^([0-9])/, `${fallback[0]}_$1`).slice(0, 40).replace(/_+$/, "") || fallback;
  let name = base, n = 2;
  while (taken.includes(name)) name = `${base}_${n++}`;
  return name;
}

function blank(type: FieldType, title: string): FieldSpec {
  switch (type) {
    case "choice": return { type: "string", title, enum: ["option_1"] };
    case "choices": return { type: "array", title, items: { type: "string", enum: ["option_1"] } };
    case "yesno": return { type: "boolean", title };
    case "number": return { type: "number", title };
    case "date": return { type: "string", title, format: "date" };
    case "email": return { type: "string", title, format: "email" };
    case "group": return { type: "object", title, properties: { first_question: { type: "string", title: "First question" } } };
    default: return { type: "string", title };
  }
}

export function addField(form: FormDef, block: number, label: string, type: FieldType): { form: FormDef; name: string } {
  const name = newName(label, Object.keys(form.schema.properties));
  const blocks = blocksOf(form).map((b) => ({ ...b, fields: [...b.fields] }));
  let next = setSpec(form, name, blank(type, label));
  if (type === "long") next = setUi(next, name, { widget: "textarea" });
  blocks[block].fields.push(name);
  return { form: withBlocks(next, blocks), name };
}
export function addSection(form: FormDef, title: string, label: string, type: FieldType): { form: FormDef; name: string } {
  const blocks = blocksOf(form);
  const at = blocks.findIndex((b) => b.title === null);
  const index = at < 0 ? blocks.length : at;
  blocks.splice(index, 0, { title, fields: [] });
  const keep = blocks.filter((b) => b.title !== null || b.fields.length > 0);
  const name = newName(label, Object.keys(form.schema.properties));
  let next = setSpec(form, name, blank(type, label));
  if (type === "long") next = setUi(next, name, { widget: "textarea" });
  keep[index].fields.push(name);
  return { form: withBlocks(next, keep), name };
}
export function addChild(form: FormDef, group: string, label: string, type: FieldType): { form: FormDef; name: string } {
  const child = newName(label, Object.keys(form.schema.properties[group].properties ?? {}));
  const path = `${group}/${child}`;
  let next = setSpec(form, path, blank(type, label));
  if (type === "long") next = setUi(next, path, { widget: "textarea" });
  return { form: next, name: path };
}

export function removeField(form: FormDef, path: string): FormDef {
  const [a, b] = split(path);
  let next = setUi(setRequired(form, path, false), path, { widget: undefined, help: undefined, placeholder: undefined, show_if: undefined, labels: undefined });
  if (b !== undefined) {
    const { [b]: _gone, ...kids } = next.schema.properties[a].properties ?? {};
    return setSpec(next, a, { ...next.schema.properties[a], properties: kids });
  }
  for (const child of Object.keys(next.schema.properties[a].properties ?? {})) next = setUi(next, `${a}/${child}`, { widget: undefined, help: undefined, placeholder: undefined, show_if: undefined, labels: undefined });
  const blocks = blocksOf(next).map((x) => ({ ...x, fields: x.fields.filter((f) => f !== a) }));
  const { [a]: _gone, ...props } = next.schema.properties;
  return withBlocks({ ...next, schema: { ...next.schema, properties: props } }, blocks);
}

/** Another kind of answer for the same question: its name, wording, help and condition stay; what only fitted the old kind goes. */
export function changeType(form: FormDef, path: string, type: FieldType): FormDef {
  const old = specAt(form, path)!, ui = uiAt(form, path);
  const choice = type === "choice" || type === "choices";
  const options = optionsOf(old);
  const spec = blank(type, old.title ?? "");
  if (old.description) spec.description = old.description;
  if (choice && options.length) { if (type === "choice") spec.enum = options; else spec.items = { type: "string", enum: options }; }
  const labels = choice && options.length ? ui.labels : undefined;
  return setUi(setSpec(form, path, spec), path, { widget: type === "long" ? "textarea" : undefined, placeholder: undefined, labels });
}

export function setOptions(form: FormDef, path: string, options: string[], labels: Record<string, string>): FormDef {
  const spec = specAt(form, path)!;
  const next = spec.type === "array" ? { ...spec, items: { type: "string" as const, enum: options } } : { ...spec, enum: options };
  if (next.default !== undefined && spec.type !== "array" && !options.includes(next.default as string)) delete next.default;
  return setUi(setSpec(form, path, next), path, { labels: Object.fromEntries(Object.entries(labels).filter(([k]) => options.includes(k))) });
}

// ---------- conditions ----------

/** The field names a condition reads. */
export function ruleVars(rule: unknown, out: Set<string> = new Set()): Set<string> {
  if (Array.isArray(rule)) rule.forEach((r) => ruleVars(r, out));
  else if (rule && typeof rule === "object") {
    for (const [op, v] of Object.entries(rule)) { if (op === "var" && typeof v === "string") out.add(v); else ruleVars(v, out); }
  }
  return out;
}
/** Whether a condition compares the field with this option. */
function usesOption(rule: unknown, field: string, option: string): boolean {
  if (Array.isArray(rule)) return rule.some((r) => usesOption(r, field, option));
  if (!rule || typeof rule !== "object") return false;
  return Object.entries(rule).some(([op, v]) =>
    ((op === "==" || op === "!=" || op === "in") && ruleVars(v).has(field) && JSON.stringify(v).includes(JSON.stringify(option))) || usesOption(v, field, option));
}

/** The questions and documents whose condition reads `field` (or its `option`), in words. */
export function usedBy(form: FormDef, documents: { label: string; required_if: Rule }[], field: string, option?: string): string[] {
  const hit = (rule: Rule | undefined) => rule !== undefined && (option === undefined ? ruleVars(rule).has(field) : usesOption(rule, field, option));
  return [
    ...Object.entries(form.ui?.fields ?? {}).filter(([, ui]) => hit(ui.show_if)).map(([key]) => `the question "${titleOf(form, key.replace(".", "/"))}"`),
    ...documents.filter((d) => hit(d.required_if)).map((d) => `the document "${d.label}"`),
  ];
}

/** The questions a condition on `path` may read: those shown before it, and not groups. */
export function earlier(form: FormDef, path: string): string[] {
  const [a] = split(path);
  let order: string[] = [];
  try { order = displayOrder(form); } catch { return []; }
  return order.slice(0, Math.max(0, order.indexOf(a))).filter((n) => form.schema.properties[n]?.type !== "object");
}
