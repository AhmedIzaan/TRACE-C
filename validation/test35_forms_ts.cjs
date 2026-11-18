// T2.2 parity check, browser side: runs frontend/lib/forms.ts (types stripped, otherwise unchanged) over the cases in
// validation/forms_parity.json and compares with the expected errors, shown fields and JSONLogic results. The Python side
// (backend/app/formschema.py) runs the same file in validation/test35_forms.py.
//
//   node validation/test35_forms_ts.cjs            (from the repo root; `typescript` is found in frontend/node_modules)
//
// Exit code 0 and "ALL OK" when every case agrees; otherwise each difference is printed and the exit code is 1.
const fs = require("fs");
const os = require("os");
const path = require("path");
const root = path.resolve(__dirname, "..");
const ts = require(require.resolve("typescript", { paths: [path.join(root, "frontend")] }));

const source = fs.readFileSync(path.join(root, "frontend", "lib", "forms.ts"), "utf8");
const js = ts.transpileModule(source, { compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2020 } }).outputText;
const dir = fs.mkdtempSync(path.join(os.tmpdir(), "t22ts-"));
fs.writeFileSync(path.join(dir, "forms.js"), js);
const forms = require(path.join(dir, "forms.js"));

const data = JSON.parse(fs.readFileSync(path.join(__dirname, "forms_parity.json"), "utf8"));
const same = (a, b) => JSON.stringify(a) === JSON.stringify(b);
let checks = 0;
const failures = [];
const check = (ok, what, detail) => { checks++; if (!ok) failures.push(`${what}${detail ? `\n    ${detail}` : ""}`); };

for (const c of data.cases) {
  const errors = forms.validate(c.form, c.answers);
  check(same(errors, c.errors), `errors: ${c.name}`, `expected ${JSON.stringify(c.errors)}\n    got      ${JSON.stringify(errors)}`);
  if (!Array.isArray(c.answers)) {
    const shown = forms.resolve(c.form, c.answers).shown;
    check(same(shown, c.shown), `shown: ${c.name}`, `expected ${JSON.stringify(c.shown)}\n    got      ${JSON.stringify(shown)}`);
  }
}
for (const r of data.rules) {
  const got = forms.evaluate(r.rule, r.answers);
  check(got === r.result, `rule ${JSON.stringify(r.rule)} over ${JSON.stringify(r.answers)}`, `expected ${r.result}, got ${got}`);
}

fs.rmSync(dir, { recursive: true, force: true });
if (failures.length) {
  console.log(failures.join("\n"));
  console.log(`\nFAILED: ${failures.length} of ${checks} checks`);
  process.exit(1);
}
console.log(`ALL OK (${checks} checks: ${data.cases.length} cases, ${data.rules.length} rules)`);
