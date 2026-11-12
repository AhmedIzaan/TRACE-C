// The actual frontend logic for the seals agent comparison (test21_seals_agent.py). Not a reimplementation:
// it loads frontend/lib/findings.ts and lib/seals.ts after tsc compiled them (see the test's `ts` mode).
//   node test21_ts.js findings <sheets.json> <YYYY-MM-DD>  -> the seal findings the Findings page builds
//   node test21_ts.js dates <battery.json>                 -> parseSealDate / sheetDate of each text, as YYYY-MM-DD
// `today` is injected by making `new Date()` (no arguments) return noon of that day, local time. TS_OUT is the
// folder of the compiled .js (the folder that holds lib/).
const fs = require("fs");
const [mode, file, today] = process.argv.slice(2);
if (today) {
  const RealDate = Date;
  const [y, m, d] = today.split("-").map(Number);
  const fixed = new RealDate(y, m - 1, d, 12, 0, 0).getTime();
  global.Date = class extends RealDate {
    constructor(...a) { a.length ? super(...a) : super(fixed); }
    static now() { return fixed; }
  };
}
const iso = (d) => d && `${String(d.getFullYear()).padStart(4, "0")}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;

if (mode === "dates") {
  const { parseSealDate, sheetDate } = require(process.env.TS_OUT + "/lib/seals.js");
  const battery = JSON.parse(fs.readFileSync(file, "utf8"));
  console.log(JSON.stringify({
    seal: battery.seal.map((t) => iso(parseSealDate(t))),
    sheet: battery.sheet.map((t) => iso(sheetDate({ sources: { read: { title_block: { date: t } } } }))),
  }));
} else {
  const { buildFindings } = require(process.env.TS_OUT + "/lib/findings.js");
  const sheets = JSON.parse(fs.readFileSync(file, "utf8"));
  const sheetByPage = new Map(sheets.map((s) => [s.page_id, s]));
  const found = buildFindings({ sheets, sheetByPage, links: [], compare: [], documents: [] }).filter((f) => f.kind === "seal");
  const boxOf = (focus) => {   // the box a "seal:<page>[:<i>]" focus key stands for, as the viewer reads it
    if (!focus) return null;
    const [, pageId, i] = focus.split(":");
    const s = sheetByPage.get(pageId);
    return (i !== undefined ? s.sources.read?.seals?.[Number(i)]?.box : null) ?? s.seal_box ?? null;
  };
  console.log(JSON.stringify(found.map((f) => ({
    id: f.id, tone: f.tone, status: f.status, sentence: f.sentence, sub: f.sub, where: f.where,
    targets: [{ pageId: f.pageId, box: boxOf(f.focus) }, ...f.also.map((a) => ({ pageId: a.pageId, box: boxOf(a.focus) }))],
  }))));
}
