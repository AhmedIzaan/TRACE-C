// T0.8 proof helper: runs the Findings page's own TypeScript (frontend/lib/findings.ts and what it imports,
// unchanged) on API JSON and prints the "compare" and "citation" findings it builds.
//
//   node validation/test22_ts_findings.cjs <frontend/lib dir> <dir with links/sheets/documents/compare .json> <out.json>
//
// `typescript` is found through NODE_PATH (e.g. the main folder's frontend/node_modules). The files are only
// transpiled (types stripped), never edited. The Carbon icon package is replaced by an empty stub (icons are not
// used by the logic). Run with TZ=UTC: fmtMonth() shows a date in the machine's time zone.
const fs = require("fs");
const os = require("os");
const path = require("path");
const ts = require("typescript");

const [libDir, jsonDir, outFile] = process.argv.slice(2);
const build = fs.mkdtempSync(path.join(os.tmpdir(), "t08ts-"));
fs.mkdirSync(path.join(build, "lib"));
for (const name of fs.readdirSync(libDir).filter((f) => /\.tsx?$/.test(f) && !/\.d\.ts$/.test(f))) {
  if (name === "data.tsx") continue; // React hooks; not needed
  const js = ts.transpileModule(fs.readFileSync(path.join(libDir, name), "utf8"), {
    compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2020, jsx: ts.JsxEmit.ReactJSX },
  }).outputText;
  fs.writeFileSync(path.join(build, "lib", name.replace(/\.tsx?$/, ".js")), js);
}
const stub = path.join(build, "node_modules", "@carbon", "icons-react");
fs.mkdirSync(stub, { recursive: true });
fs.writeFileSync(path.join(stub, "index.js"), "module.exports = new Proxy({}, { get: () => () => null });");

const load = (n) => JSON.parse(fs.readFileSync(path.join(jsonDir, `${n}.json`), "utf8"));
const sheets = load("sheets");
const src = {
  links: load("links"), sheets, compare: load("compare"), documents: load("documents"),
  sheetByPage: new Map(sheets.map((s) => [s.page_id, s])),
};
const { buildFindings } = require(path.join(build, "lib", "findings.js"));
const found = buildFindings(src).filter((f) => f.kind === "compare" || f.kind === "citation");
const sample = new Date("2020-07-01").toLocaleDateString(undefined, { year: "numeric", month: "short" });
fs.writeFileSync(outFile, JSON.stringify({ month_sample: sample, tz: process.env.TZ || null, findings: found }, null, 1));
console.log(`${found.length} findings (${found.filter((f) => f.kind === "compare").length} compare, ${found.filter((f) => f.kind === "citation").length} citation); 2020-07-01 shows as "${sample}"`);
fs.rmSync(build, { recursive: true, force: true });
