// The browser's half of the form rules (T2.2). A line-for-line port of backend/app/formschema.py (what answers mean, which fields are
// shown, which answers are wrong, and the words of the messages) and of backend/app/jsonlogic.py (the conditions in `show_if`).
// The server decides; this lets the form react as you type. validation/forms_parity.json holds cases that both run
// (validation/test35_forms.py, validation/test35_forms_ts.cjs), so the two cannot drift. No imports: the parity script runs this file as is.

export type Rule = boolean | { [op: string]: unknown };
export type FieldSpec = {
  type: "string" | "number" | "integer" | "boolean" | "array" | "object";
  title?: string; description?: string; default?: unknown;
  enum?: string[]; format?: "date" | "email"; minLength?: number; maxLength?: number; pattern?: string;
  minimum?: number; maximum?: number;
  items?: { type: "string"; enum: string[] }; minItems?: number; maxItems?: number;
  properties?: Record<string, FieldSpec>; required?: string[];
};
export type FieldUi = { widget?: string; help?: string; placeholder?: string; show_if?: Rule; labels?: Record<string, string> };
export type Section = { title: string; description?: string | null; fields: string[] };
export type FormDef = {
  schema: { type?: string; title?: string; description?: string; properties: Record<string, FieldSpec>; required?: string[] };
  ui?: { order?: string[]; sections?: Section[]; fields?: Record<string, FieldUi>; exclusive?: boolean };
};
export type Answers = Record<string, unknown>;
export type FormError = { path: string; message: string };
export type FieldKind = "text" | "enum" | "date" | "number" | "boolean" | "choices" | "group";

export const MAX_TEXT = 10_000;

const hasOwn = (o: object, k: string) => Object.prototype.hasOwnProperty.call(o, k);
const isObj = (v: unknown): v is Record<string, unknown> => typeof v === "object" && v !== null && !Array.isArray(v);

// ---------- JSONLogic (backend/app/jsonlogic.py) ----------

const truthy = (v: unknown): boolean => {
  if (v === null || v === undefined) return false;
  if (typeof v === "boolean") return v;
  if (typeof v === "number") return v !== 0;
  if (typeof v === "string") return v.length > 0;
  if (Array.isArray(v)) return v.length > 0;
  return isObj(v) ? Object.keys(v).length > 0 : false;
};

/** Equality without type conversion: true is not 1, 1 is not "1"; lists and objects compare item by item. */
function same(a: unknown, b: unknown): boolean {
  if (typeof a === "boolean" || typeof b === "boolean") return typeof a === "boolean" && typeof b === "boolean" && a === b;
  if (typeof a === "number" && typeof b === "number") return a === b;
  if (Array.isArray(a) && Array.isArray(b)) return a.length === b.length && a.every((x, i) => same(x, b[i]));
  if (isObj(a) && isObj(b)) {
    const ka = Object.keys(a), kb = Object.keys(b);
    return ka.length === kb.length && ka.every((k) => hasOwn(b, k) && same(a[k], b[k]));
  }
  return typeof a === typeof b && a === b;
}

function value(rule: unknown, answers: Answers): unknown {
  if (!isObj(rule)) return rule;
  const keys = Object.keys(rule);
  if (keys.length !== 1) throw new Error("a rule has exactly one operator");
  const op = keys[0], raw = rule[op];
  if (op === "var") return typeof raw === "string" && hasOwn(answers, raw) ? answers[raw] ?? null : null;
  const args = Array.isArray(raw) ? raw : [raw];
  switch (op) {
    case "==": return same(value(args[0], answers), value(args[1], answers));
    case "!=": return !same(value(args[0], answers), value(args[1], answers));
    case "!": return !truthy(value(args[0], answers));
    case "in": {
      const needle = value(args[0], answers), hay = value(args[1], answers);
      if (typeof hay === "string") return typeof needle === "string" && hay.includes(needle);
      return Array.isArray(hay) && hay.some((h) => same(needle, h));
    }
    case "and": return args.every((a) => truthy(value(a, answers)));
    case "or": return args.some((a) => truthy(value(a, answers)));
    default: throw new Error(`unknown operator ${op}`);
  }
}

/** True or false for `rule` over the form's answers. A field with no answer is null. */
export const evaluate = (rule: Rule, answers: Answers): boolean => truthy(value(rule, answers ?? {}));

// ---------- layout ----------

export function kindOf(spec: FieldSpec): FieldKind {
  switch (spec.type) {
    case "string": return spec.format === "date" ? "date" : spec.enum ? "enum" : "text";
    case "number": case "integer": return "number";
    case "boolean": return "boolean";
    case "array": return "choices";
    default: return "group";
  }
}

/** Top-level field names in the order they are shown: sections first, then the rest (`order`, else schema order). */
export function displayOrder(form: FormDef): string[] {
  const ui = form.ui ?? {};
  const props = Object.keys(form.schema.properties);
  const order = (ui.order ?? []).filter((n) => props.includes(n));
  const rest = [...order, ...props.filter((n) => !order.includes(n))];
  const listed = (ui.sections ?? []).flatMap((s) => s.fields ?? []);
  return [...listed, ...rest.filter((n) => !listed.includes(n))];
}

/** The sections in display order; fields not in a section follow in one untitled section. */
export function layout(form: FormDef): Section[] {
  const names = displayOrder(form);
  const sections: Section[] = (form.ui?.sections ?? []).map((s) => ({ title: s.title, description: s.description ?? null, fields: [...s.fields] }));
  const listed = new Set(sections.flatMap((s) => s.fields));
  const rest = form.ui?.exclusive ? [] : names.filter((n) => !listed.has(n));      // `exclusive`: the caller shows these sections only (one step of the wizard), not the fields no section names
  if (rest.length) sections.push({ title: "", description: null, fields: rest });
  return sections;
}

/** The answers a new form starts with: each field's default. */
export function initialAnswers(form: FormDef): Answers {
  const out: Answers = {};
  for (const [name, spec] of Object.entries(form.schema.properties)) {
    if (spec.type === "object") {
      const kids: Answers = {};
      for (const [k, s] of Object.entries(spec.properties ?? {})) if (s.default !== undefined && s.default !== null) kids[k] = s.default;
      if (Object.keys(kids).length) out[name] = kids;
    } else if (spec.default !== undefined && spec.default !== null) out[name] = spec.default;
  }
  return out;
}

// ---------- which fields count ----------

const empty = (v: unknown) => v === null || v === undefined || v === "" || (Array.isArray(v) && v.length === 0);

function clean(answers: Answers): Answers {
  const out: Answers = {};
  for (const [name, v0] of Object.entries(answers)) {
    let v = v0;
    if (isObj(v)) v = Object.fromEntries(Object.entries(v).filter(([, x]) => !empty(x)));
    if (!empty(v)) out[name] = v;
  }
  return out;
}

const showIf = (form: FormDef, path: string): Rule | undefined => {
  const hints = form.ui?.fields;
  return hints && hasOwn(hints, path) ? hints[path]?.show_if : undefined;
};

/** A condition that cannot be evaluated (the form is mid-edit) does not hide the field; the server reports it when the form is checked. */
function passes(rule: Rule | undefined, visible: Answers): boolean {
  if (rule === undefined) return true;
  try { return evaluate(rule, visible); } catch { return true; }
}

/** The answers that count (hidden fields and empty values removed) and the paths on screen for them, in display order ("g" is a group, "g/f" its field). */
export function resolve(form: FormDef, answers: Answers): { visible: Answers; shown: string[] } {
  const props = form.schema.properties;
  const given = clean(answers);
  const visible: Answers = {};
  const shown: string[] = [];
  for (const name of displayOrder(form)) {
    if (!passes(showIf(form, name), visible)) continue;
    shown.push(name);
    const spec = props[name];
    if (spec.type !== "object") {
      if (hasOwn(given, name)) visible[name] = given[name];
      continue;
    }
    const mine = given[name];
    if (mine !== undefined && !isObj(mine)) { visible[name] = mine; continue; }
    const have = (mine ?? {}) as Answers, kept: Answers = {};
    for (const child of Object.keys(spec.properties ?? {})) {
      if (!passes(showIf(form, `${name}.${child}`), visible)) continue;
      shown.push(`${name}/${child}`);
      if (hasOwn(have, child)) kept[child] = have[child];
    }
    visible[name] = kept;
  }
  return { visible, shown };
}

// ---------- which answers are wrong ----------

const TYPE_MESSAGE: Record<string, string> = {
  string: "Must be text.", number: "Must be a number.", integer: "Must be a whole number.", boolean: "Must be yes or no.",
  array: "Must be a list of choices.", object: "Must be a group of answers.",
};
const isDate = (v: string): boolean => {
  if (!/^[0-9]{4}-[0-9]{2}-[0-9]{2}$/.test(v)) return false;
  const y = Number(v.slice(0, 4)), m = Number(v.slice(5, 7)), d = Number(v.slice(8, 10));
  if (y < 1) return false;
  const t = new Date(0);
  t.setUTCFullYear(y, m - 1, d);
  return t.getUTCFullYear() === y && t.getUTCMonth() === m - 1 && t.getUTCDate() === d;
};
const isEmail = (v: string) => v.length <= 254 && /^[^@ \t\r\n]+@[^@ \t\r\n]+\.[^@ \t\r\n]+$/.test(v);

/** The first failing rule of a text, number or yes/no answer, or null. */
function firstProblem(spec: FieldSpec, v: unknown): string | null {
  switch (spec.type) {
    case "string": {
      if (typeof v !== "string") return TYPE_MESSAGE.string;
      if (spec.enum && !spec.enum.includes(v)) return "Choose one of the listed options.";
      if (spec.format === "date" && !isDate(v)) return "Enter a date as YYYY-MM-DD, for example 2026-03-31.";
      if (spec.format === "email" && !isEmail(v)) return "Enter an email address, like name@example.com.";
      const length = [...v].length;
      if (spec.minLength !== undefined && length < spec.minLength) return `Use at least ${spec.minLength} characters.`;
      const most = spec.maxLength ?? MAX_TEXT;
      if (length > most) return `Use at most ${most} characters.`;
      if (spec.pattern !== undefined && !new RegExp(spec.pattern).test(v)) return "Does not match the expected format.";
      return null;
    }
    case "number": case "integer": {
      if (typeof v !== "number" || !Number.isFinite(v) || (spec.type === "integer" && !Number.isInteger(v))) return TYPE_MESSAGE[spec.type];
      if (spec.minimum !== undefined && v < spec.minimum) return `Must be at least ${spec.minimum}.`;
      if (spec.maximum !== undefined && v > spec.maximum) return `Must be at most ${spec.maximum}.`;
      return null;
    }
    case "boolean": return typeof v === "boolean" ? null : TYPE_MESSAGE.boolean;
    default: return null;
  }
}

/** The problems with one answer: the first failing rule of the field, then of each chosen option (path "tags/1"). */
export function fieldErrors(spec: FieldSpec, v: unknown, path: string): FormError[] {
  if (spec.type !== "array") {
    const message = firstProblem(spec, v);
    return message ? [{ path, message }] : [];
  }
  if (!Array.isArray(v)) return [{ path, message: TYPE_MESSAGE.array }];
  const out: FormError[] = [];
  let message: string | null = null;
  if (spec.minItems !== undefined && v.length < spec.minItems) message = `Choose at least ${spec.minItems}.`;
  else if (spec.maxItems !== undefined && v.length > spec.maxItems) message = `Choose at most ${spec.maxItems}.`;
  else if (new Set(v.map((x) => JSON.stringify(x))).size !== v.length) message = "Each option can be chosen only once.";
  if (message) out.push({ path, message });
  const options = spec.items?.enum ?? [];
  v.forEach((x, i) => {
    if (typeof x !== "string") out.push({ path: `${path}/${i}`, message: TYPE_MESSAGE.string });
    else if (!options.includes(x)) out.push({ path: `${path}/${i}`, message: "Choose only from the listed options." });
  });
  return out;
}

/** Problems with `answers` for `form` (empty: the answers are good). The same rules, order and words as formschema.validate on the server. */
export function validate(form: FormDef, answers: Answers): FormError[] {
  if (!isObj(answers)) return [{ path: "", message: "The answers must be an object of field: answer." }];
  const props = form.schema.properties;
  const errors: FormError[] = [];
  for (const name of Object.keys(answers).sort()) {
    if (!hasOwn(props, name)) errors.push({ path: name, message: "Not a field of this form." });
    else if (props[name].type === "object" && isObj(answers[name])) {
      for (const c of Object.keys(answers[name] as object).sort()) if (!hasOwn(props[name].properties ?? {}, c)) errors.push({ path: `${name}/${c}`, message: "Not a field of this form." });
    }
  }
  const { visible, shown } = resolve(form, answers);
  const required = new Set(form.schema.required ?? []);
  for (const path of shown) {
    const [name, child] = path.split("/");
    const spec = child === undefined ? props[name] : props[name].properties![child];
    if (spec.type === "object") {
      if (!isObj(visible[name])) errors.push({ path, message: TYPE_MESSAGE.object });
      continue;
    }
    const parent = child === undefined ? visible : visible[name];
    if (!isObj(parent)) continue;
    const key = child ?? name;
    const wanted = child === undefined ? required.has(key) : (props[name].required ?? []).includes(key);
    if (!hasOwn(parent, key)) { if (wanted) errors.push({ path, message: "This field is required." }); }
    else errors.push(...fieldErrors(spec, parent[key], path));
  }
  return errors;
}
