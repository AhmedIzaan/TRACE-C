// `npm run check:text` (T3.9, A7): screen text must go through `t()` (lib/i18n.ts), not be written into components.
// Checks the files listed in scripts/text-scope.json (the screens already converted; add a file there when you convert it, so it cannot slip back):
//   .tsx: words written between tags, and words in the text props (title, placeholder, aria-label, alt, label, what, sub, helper, message).
//   .ts:  string literals of two or more words (a sentence) outside imports and types.
// A line may carry `// text-ok: <why>` for text that is not for people (a CSS value, a key, a code).
const fs = require("fs");
const path = require("path");
const ts = require("typescript");

const root = path.join(__dirname, "..");
const scope = JSON.parse(fs.readFileSync(path.join(__dirname, "text-scope.json"), "utf8")).files;
const PROPS = new Set(["title", "placeholder", "aria-label", "alt", "label", "what", "sub", "helper", "message"]);
const words = (s) => /[A-Za-z]{2,}/.test(s);
const problems = [];

for (const rel of scope) {
  const file = path.join(root, rel);
  const source = fs.readFileSync(file, "utf8");
  const sf = ts.createSourceFile(file, source, ts.ScriptTarget.Latest, true, rel.endsWith(".tsx") ? ts.ScriptKind.TSX : ts.ScriptKind.TS);
  const lines = source.split(/\r?\n/);
  const report = (node, what) => {
    const line = sf.getLineAndCharacterOfPosition(node.getStart()).line;
    if (/text-ok:/.test(lines[line])) return;
    problems.push(`${rel}:${line + 1}: ${what}`);
  };
  const visit = (node) => {
    if (ts.isImportDeclaration(node) || ts.isTypeNode(node) || ts.isInterfaceDeclaration(node) || ts.isTypeAliasDeclaration(node)) return;
    if (ts.isJsxText(node) && words(node.getText().replace(/&\w+;/g, " "))) report(node, `text in the markup: ${JSON.stringify(node.getText().trim().slice(0, 40))}`);
    if (ts.isJsxAttribute(node) && PROPS.has(node.name.getText()) && node.initializer && ts.isStringLiteral(node.initializer) && words(node.initializer.text)) {
      report(node, `${node.name.getText()}=${JSON.stringify(node.initializer.text.slice(0, 40))}`);
    }
    if (rel.endsWith(".ts") && (ts.isStringLiteral(node) || ts.isNoSubstitutionTemplateLiteral(node)) && /\S\s+\S/.test(node.text) && words(node.text)
        && !ts.isCaseClause(node.parent) && !(ts.isCallExpression(node.parent) && node.parent.expression.getText() === "t")) {
      report(node, `a sentence in code: ${JSON.stringify(node.text.slice(0, 40))}`);
    }
    ts.forEachChild(node, visit);
  };
  visit(sf);
}

if (problems.length) {
  console.error(`Screen text written straight into ${new Set(problems.map((p) => p.split(":")[0])).size} file(s); move it to lib/messages/en.ts and use t():\n  ${problems.join("\n  ")}`);
  process.exit(1);
}
console.log(`check:text ok (${scope.length} files, all text through t())`);
