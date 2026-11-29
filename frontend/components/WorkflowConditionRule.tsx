import type { FieldSpec, Rule } from "@/lib/forms";

export function defaultConditionValue(field: FieldSpec) {
  if (field.type === "boolean") return true;
  if (field.type === "number" || field.type === "integer") return 0;
  return field.enum?.[0] ?? "";
}

type ComparisonValue = string | number | boolean;

function comparison(rule: Rule): { field: string; value: ComparisonValue } | undefined {
  if (typeof rule !== "object" || Object.keys(rule).length !== 1) return;
  const args = rule["=="];
  if (!Array.isArray(args) || args.length !== 2) return;
  const [ref, value] = args;
  if (ref && typeof ref === "object" && Object.keys(ref).length === 1 && typeof ref.var === "string"
    && (typeof value === "boolean" || typeof value === "number" || typeof value === "string")) {
    return { field: ref.var, value };
  }
}

export default function WorkflowConditionRule({ fields, rule, disabled, onChange }: {
  fields: [string, FieldSpec][];
  rule: Rule;
  disabled: boolean;
  onChange: (rule: Rule) => void;
}) {
  const selected = comparison(rule);
  const field = fields.find(([key]) => key === selected?.field)?.[1];
  const fieldKey = field && selected ? selected.field : "";
  const setValue = (value: ComparisonValue) => onChange({ "==": [{ var: fieldKey }, value] });

  return <>
    <label className="field"><span className="field__label">Form field</span>
      <select className="select" value={fieldKey} disabled={disabled} onChange={(event) => {
        const key = event.target.value;
        const spec = fields.find(([name]) => name === key)?.[1];
        if (spec) onChange({ "==": [{ var: key }, defaultConditionValue(spec)] });
      }}>
        <option value="" disabled>Choose a form field</option>
        {fields.map(([key, spec]) => <option key={key} value={key}>{spec.title ?? key}</option>)}
      </select>
    </label>
    {field && selected ? <label className="field"><span className="field__label">Equals</span>
      {field.type === "boolean" ? <select className="select" value={String(selected.value)} disabled={disabled} onChange={(event) => setValue(event.target.value === "true")}>
        <option value="true">Yes</option><option value="false">No</option>
      </select> : field.enum ? <select className="select" value={String(selected.value)} disabled={disabled} onChange={(event) => setValue(event.target.value)}>
        {field.enum.map((value) => <option key={value} value={value}>{value}</option>)}
      </select> : field.type === "number" || field.type === "integer" ? <input className="input" type="number" step={field.type === "integer" ? 1 : "any"} value={String(selected.value)} disabled={disabled}
        onChange={(event) => { if (Number.isFinite(event.target.valueAsNumber)) setValue(event.target.valueAsNumber); }} />
        : <input className="input" value={String(selected.value)} disabled={disabled} onChange={(event) => setValue(event.target.value)} />}
    </label> : <p className="helper">Current rule: <code>{JSON.stringify(rule)}</code></p>}
    <p className="helper">Connected checks run when the rule matches. If an answer is unavailable, the checks still run.</p>
  </>;
}
