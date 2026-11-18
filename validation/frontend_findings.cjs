// (Set API_HEADERS to a JSON object of request headers, for a logged-in API.)
// Runs the real frontend findings code (frontend/lib/findings.ts) on a project's data from the API and prints the
// result as JSON. Used by test20 to prove an agent gives the same findings as the page did.
//
//   NODE_PATH=<a frontend node_modules with typescript, react and @carbon/icons-react> \
//   node validation/frontend_findings.cjs <api base> <project id> <out.json> [kind]
//
// The .ts files are transpiled one by one (no bundler, no type check) into a temp folder and loaded with require.
const fs = require("fs");
const os = require("os");
const path = require("path");
const ts = require("typescript");

const [api, projectId, out, kind = "reference"] = process.argv.slice(2);
const lib = path.join(__dirname, "..", "frontend", "lib");
const tmp = fs.mkdtempSync(path.join(os.tmpdir(), "fe-findings-"));
for (const file of fs.readdirSync(lib).filter((f) => f.endsWith(".ts"))) {
  const js = ts.transpileModule(fs.readFileSync(path.join(lib, file), "utf8"), {
    compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2020, jsx: ts.JsxEmit.ReactJSX },
  }).outputText;
  fs.writeFileSync(path.join(tmp, file.replace(/\.ts$/, ".js")), js);
}
const { buildFindings } = require(path.join(tmp, "findings.js"));

(async () => {
  const get = async (p) => {
    const r = await fetch(`${api}/projects/${projectId}/${p}`, { headers: JSON.parse(process.env.API_HEADERS || "{}") });
    if (!r.ok) throw new Error(`${p}: ${r.status}`);
    return r.json();
  };
  // The same four calls the page makes (frontend/lib/data.tsx).
  const [links, sheets, compare, documents] = await Promise.all([get("links"), get("sheets"), get("facts/compare"), get("documents")]);
  const sheetByPage = new Map(sheets.map((s) => [s.page_id, s]));
  const found = buildFindings({ links, sheets, compare, documents, sheetByPage }).filter((f) => f.kind === kind);
  fs.writeFileSync(out, JSON.stringify(found, null, 1));
  // The API gives callouts on one page in no defined order; the page's findings depend on it. Keep it for the diff.
  fs.writeFileSync(out.replace(/\.json$/, ".order.json"), JSON.stringify(links.map((l) => l.id)));
  fs.rmSync(tmp, { recursive: true, force: true });
  console.log(`${found.length} ${kind} findings from the frontend code -> ${out}`);
})().catch((e) => { console.error(e); process.exit(1); });
