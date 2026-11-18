// Accessibility scan (T10.4): axe-core (WCAG 2.0/2.1 A and AA, best practice) on the portal and staff screens at 1440 and 390 px, as the demo applicant and review lead.
//   mkdir a11y && cd a11y && npm init -y && npm i axe-core puppeteer-core && cp ../validation/a11y_scan.cjs run.cjs
//   DEMO_PROJECTS=<in-review project id>,<project with sheets id> BASE=http://localhost:3002 DEMO_LOGINS=../cache/demo_logins.txt node run.cjs
// Needs the demo county (validation/seed_demo.py), the frontend and API running, and Chrome. Prints one line per kind of violation; no output means none. Axe finds about a third of
// accessibility problems: keyboard use and screen-reader wording still need a person (docs/ACCESSIBILITY.md).
const puppeteer = require("puppeteer-core");
const fs = require("fs");
const axe = fs.readFileSync(require.resolve("axe-core/axe.min.js"), "utf8");
const logins = fs.readFileSync("C:/Users/User/Desktop/Work/sem 7/FYP/cache/demo_logins.txt", "utf8").split("\n");
const password = logins[1].split(": ")[1];
const BASE = process.env.BASE || "http://localhost:3002";
const CHROME = process.env.CHROME || "C:/Program Files/Google/Chrome/Application/chrome.exe";
const who = {
  applicant: { email: "demo-applicant@demo.invalid", login: "/demo/login" },
  lead: { email: "demo-lead@demo.invalid", login: "/login" },
};
async function scan(page, url, label, out, size) {
  await page.setViewport(size);
  await page.goto(BASE + url, { waitUntil: "networkidle2", timeout: 60000 }).catch(() => {});
  await new Promise(r => setTimeout(r, 1500));
  console.log("scanned", label, size.width, page.url().replace(BASE, ""), JSON.stringify((await page.title()).slice(0,30)));
  await page.evaluate(axe);
  const r = await page.evaluate(() => axe.run(document, { runOnly: ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "best-practice"] }));
  for (const v of r.violations) out.push({ page: label + " " + size.width, id: v.id, impact: v.impact, n: v.nodes.length, help: v.help, sample: v.nodes.slice(0, 2).map(n => n.target.join(" ") + " | " + (n.failureSummary || "").split("\n").slice(1, 2).join("")) });
}
(async () => {
  const browser = await puppeteer.launch({ executablePath: CHROME, headless: true });
  const out = [];
  for (const [name, w] of Object.entries(who)) {
    const ctx = await browser.createBrowserContext(); const page = await ctx.newPage();
    await page.goto(BASE + w.login, { waitUntil: "networkidle2", timeout: 90000 }); await page.waitForSelector("input[type=email]", { timeout: 60000 }).catch(async () => { console.log("no email field at", page.url(), (await page.title()), (await page.evaluate(() => document.body.innerText.slice(0, 200)))); process.exit(1); });
    await page.type("input[type=email]", w.email);
    await page.type("input[type=password]", password);
    await Promise.all([page.keyboard.press("Enter"), page.waitForNavigation({ waitUntil: "networkidle2", timeout: 30000 }).catch(() => {})]);
    await new Promise(r => setTimeout(r, 1500));
    const [E, O] = (process.env.DEMO_PROJECTS || "").split(","); // E: an application in review; O: a project with extracted sheets (ids from the demo county)
    const urls = name === "applicant" ? ["/demo/apply/house"] : ["/settings/county","/settings/queues","/settings/templates","/settings/permit-types",`/projects/${E}`,`/projects/${E}/comments`,`/projects/${E}/intake`,`/projects/${E}/versions`,`/projects/${E}/setup`,`/projects/${O}`,`/projects/${O}/sheets`,`/projects/${O}/references`,`/projects/${O}/values`,`/projects/${O}/compare`,`/projects/${O}/reports`,`/projects/${O}/notes`,`/projects/${O}/search`];
    for (const u of urls) for (const size of [{ width: 1440, height: 900 }, { width: 390, height: 800 }]) await scan(page, u, name + ":" + u, out, size);
    await ctx.close();
  }
  await browser.close();
  fs.writeFileSync("report.json", JSON.stringify(out, null, 1));
  const byId = {};
  for (const v of out) (byId[v.id] ||= []).push(v);
  for (const [id, vs] of Object.entries(byId)) console.log(id, vs[0].impact, "-", vs[0].help, "| pages:", [...new Set(vs.map(v => v.page))].length, "| e.g.", vs[0].sample[0]);
})();
