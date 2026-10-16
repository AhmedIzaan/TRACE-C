import { test, expect } from "@playwright/test";
import fs from "node:fs";
import path from "node:path";

const out = path.resolve("../../outputs/demo_ui_polish_01/after");
const sizes = [
  [1440, 900],
  [1280, 800],
  [1024, 768],
  [768, 1024],
  [390, 844],
];
let attemptedWrites = 0;
const percentSample = "curated-sample-b3598d84656d6f9b53a5739b";
test.beforeEach(async ({ context }) => {
  attemptedWrites = 0;
  fs.mkdirSync(out, { recursive: true, mode: 0o700 });
  // Presentation QA is strictly read-only, including when a control regresses.
  await context.route("**/*", (route) => {
    const u = new URL(route.request().url());
    if (["POST", "PUT", "PATCH", "DELETE"].includes(route.request().method()))
      attemptedWrites++;
    return ["localhost", "127.0.0.1"].includes(u.hostname) &&
      route.request().method() === "GET"
      ? route.continue()
      : route.abort();
  });
});
test.afterEach(() => {
  expect(attemptedWrites).toBe(0);
});
async function noOverflow(page: import("@playwright/test").Page) {
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= innerWidth,
    ),
  ).toBe(true);
}
test("real five-sample library, readable typography and original source pages at five sizes", async ({
  page,
  request,
}) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto("/");
  await expect(page.locator(".sample-card")).toHaveCount(5);
  expect(
    await page.locator("body").evaluate((el) => getComputedStyle(el).fontSize),
  ).toBe("16px");
  await expect(
    page.getByRole("link", { name: /Explore sample library/ }),
  ).toBeVisible();
  await expect
    .poll(
      () =>
        page
          .locator(".sample-image img")
          .evaluateAll((imgs) =>
            imgs.every((i) => (i as HTMLImageElement).naturalWidth > 0),
          ),
      { timeout: 60000 },
    )
    .toBe(true);
  await page.screenshot({
    path: path.join(out, "overview-desktop.png"),
    fullPage: true,
  });
  await page.goto("/samples");
  await expect(page.locator(".sample-card")).toHaveCount(5);
  const links = await page
    .locator(".sample-card h2 a")
    .evaluateAll((els) => els.map((el) => el.getAttribute("href")!));
  await page.getByLabel("Dataset", { exact: true }).selectOption("oaks");
  await expect(page.locator(".sample-card")).toHaveCount(3);
  await page
    .getByLabel("Document role", { exact: true })
    .selectOption("geotechnical");
  await expect(page.locator(".sample-card")).toHaveCount(1);
  await page.getByRole("button", { name: "Reset filters" }).click();
  await expect(page.locator(".sample-card")).toHaveCount(5);
  for (const [width, height] of sizes) {
    await page.setViewportSize({ width, height });
    await noOverflow(page);
    await page.screenshot({
      path: path.join(out, `library-${width}.png`),
      fullPage: true,
    });
  }
  const checked = [];
  for (const href of links) {
    await page.setViewportSize({ width: 1440, height: 900 });
    await page.goto(href);
    await expect(
      page.getByRole("button", { name: "Run Extraction Pipeline" }),
    ).toBeVisible();
    await expect(page.locator(".registered-outline")).toBeVisible();
    const id = href.split("/").pop();
    const r = await request.get(
      `http://127.0.0.1:8000/api/v1/samples/${id}/source-page`,
    );
    expect(r.ok()).toBeTruthy();
    const meta = await r.json();
    const [x0, y0, x1, y1] = meta.crop_bbox_pdf;
    const expectedOutline = [
      [x0, y0],
      [x1, y0],
      [x1, y1],
      [x0, y1],
    ]
      .map(([x, y]) =>
        [
          x * meta.scale_x - meta.pixel_origin[0],
          y * meta.scale_y - meta.pixel_origin[1],
        ].join(","),
      )
      .join(" ");
    const outline = await page
      .locator(".registered-outline")
      .getAttribute("points");
    expect(outline).toBe(expectedOutline);
    checked.push({
      sample_id: id,
      source_page: meta.page_number,
      rotation: meta.rotation,
      outline,
    });
    if (id === percentSample) {
      expect(meta.page_number).toBe(23);
      expect(meta.rotation).toBe(270);
      await page.screenshot({
        path: path.join(out, "workspace-desktop.png"),
        fullPage: true,
      });
      await page.getByRole("button", { name: "Focus source region" }).click();
      expect(
        await page.locator(".registered-outline").getAttribute("points"),
      ).toBe(outline);
      for (const [width, height] of sizes) {
        await page.setViewportSize({ width, height });
        await page.evaluate(() => scrollTo(0, 0));
        await expect(
          page.getByRole("button", { name: "Run Extraction Pipeline" }),
        ).toBeVisible();
        await noOverflow(page);
        await page.screenshot({
          path: path.join(out, `workspace-${width}.png`),
          fullPage: true,
        });
      }
      await page.getByRole("button", { name: "Evidence", exact: true }).click();
      await noOverflow(page);
      await page.screenshot({
        path: path.join(out, "workspace-mobile-evidence.png"),
        fullPage: true,
      });
    }
  }
  fs.writeFileSync(
    path.join(out, "source-pages.json"),
    JSON.stringify(checked, null, 2),
  );
});
test("authenticated saved evidence and reader comparison retain source boxes and review states", async ({
  page,
  request,
}) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  const listing = await request.get(
    "http://127.0.0.1:8000/api/v1/workspace/jobs",
  );
  expect(listing.ok()).toBeTruthy();
  const jobs = (await listing.json()).jobs;
  const completed = jobs.find(
    (j: { status: string; visual_proposal_count?: number }) =>
      j.status === "COMPLETED" && !j.visual_proposal_count,
  );
  if (completed) {
    await page.goto("/jobs/" + completed.job_id);
    await expect(
      page.getByRole("tab", { name: "Evidence", exact: true }),
    ).toBeVisible({ timeout: 90000 });
    await page.screenshot({
      path: path.join(out, "completed-evidence.png"),
      fullPage: true,
    });
  }
  const partial = jobs.find((j: { status: string }) => j.status === "PARTIAL");
  if (partial) {
    await page.goto("/jobs/" + partial.job_id);
    await expect(page.locator(".pipeline")).toBeVisible({ timeout: 90000 });
    await page.screenshot({
      path: path.join(out, "partial-results.png"),
      fullPage: true,
    });
  }
  await page.goto("/jobs/job-fa670b7af5600328c6128a2b");
  await expect(
    page.getByRole("tab", { name: "Reader observations" }),
  ).toBeVisible({ timeout: 90000 });
  await expect(
    page.getByText("Historical pilot / saved artifact"),
  ).toBeVisible();
  await expect(
    page.getByRole("button", { name: "Run Extraction Pipeline" }),
  ).toBeVisible();
  await page.getByRole("tab", { name: "Reader observations" }).click();
  for (const name of [/PaddleOCR \(/, /docTR \(/]) {
    await page.getByRole("tab", { name }).click();
    await expect(
      page.locator(".reading-card p").filter({ hasText: /^5%$/ }).first(),
    ).toBeVisible();
  }
  await page.screenshot({
    path: path.join(out, "historical-doctr.png"),
    fullPage: true,
  });
  await page.getByRole("tab", { name: /Gemini \(/ }).click();
  const proposal = page
    .locator(".reading-card")
    .filter({ has: page.getByText("4.5%", { exact: true }) });
  await expect(proposal).toBeVisible();
  const raw = await request.get(
    "http://127.0.0.1:8000/api/v1/workspace/history/job-fa670b7af5600328c6128a2b/results",
  );
  expect(raw.ok()).toBeTruthy();
  const result = await raw.json();
  const visual = result.sides.structural.visual_proposals.find(
    (p: { observation: { text: string } }) => p.observation.text === "4.5%",
  );
  await proposal.click();
  await expect(page.locator(".crop-canvas .observation-outline")).toBeVisible();
  // Assert unchanged model geometry against its authenticated saved record.
  const pdfPoints = await page
    .locator(".page-canvas .observation-outline")
    .getAttribute("points");
  const overview = await (
    await request.get(
      `http://127.0.0.1:8000/api/v1/samples/${percentSample}/source-page`,
    )
  ).json();
  const expectedPolygon = visual.polygon_pdf
    .map(([x, y]: [number, number]) =>
      [
        x * overview.scale_x - overview.pixel_origin[0],
        y * overview.scale_y - overview.pixel_origin[1],
      ].join(","),
    )
    .join(" ");
  expect(pdfPoints).toBe(expectedPolygon);
  expect(visual.status).toBe("REVIEW_REQUIRED");
  await page.screenshot({
    path: path.join(out, "historical-gemini-source.png"),
    fullPage: true,
  });
  for (const [width, height] of sizes) {
    await page.setViewportSize({ width, height });
    await noOverflow(page);
    if (width === 390) {
      await page.getByRole("button", { name: "Evidence", exact: true }).click();
      await noOverflow(page);
      await page.screenshot({
        path: path.join(out, "historical-mobile.png"),
        fullPage: true,
      });
    }
  }
  fs.writeFileSync(
    path.join(out, "saved-review.json"),
    JSON.stringify(
      {
        historical_job: "job-fa670b7af5600328c6128a2b",
        completed_job: completed?.job_id,
        partial_job: partial?.job_id,
        proposal_status: visual.status,
        model_polygon_unchanged: visual.polygon_pdf,
        actual_overlay: pdfPoints,
        new_requests: 0,
      },
      null,
      2,
    ),
  );
});
test("isolated synthetic running component, status motion and reduced-motion", async ({
  page,
}) => {
  await page.goto("/");
  const links = await page
    .locator('link[rel="stylesheet"]')
    .evaluateAll((els) => els.map((el) => (el as HTMLLinkElement).href));
  const html = fs.readFileSync(
    path.resolve("../../outputs/demo_ui_polish_01/synthetic-running.html"),
    "utf8",
  );
  await page.setContent(
    "<!doctype html><html><head>" +
      links.map((h) => `<link rel="stylesheet" href="${h}">`).join("") +
      "</head><body>" +
      html +
      "</body></html>",
  );
  await expect(
    page.getByText("SYNTHETIC COMPONENT TEST · NO REAL EXTRACTION"),
  ).toBeVisible();
  for (const [width, height] of sizes) {
    await page.setViewportSize({ width, height });
    await noOverflow(page);
    await page.screenshot({
      path: path.join(out, `synthetic-running-${width}.png`),
      fullPage: true,
    });
  }
  expect(
    await page
      .locator(".stage-active .stage-indicator")
      .evaluate((el) => getComputedStyle(el).animationName),
  ).toBe("active-ring");
  expect(
    await page
      .locator(".stage-success .stage-indicator")
      .first()
      .evaluate((el) => getComputedStyle(el).animationName),
  ).toBe("none");
  await page.emulateMedia({ reducedMotion: "reduce" });
  expect(
    await page
      .locator(".stage-active .stage-indicator")
      .evaluate((el) => getComputedStyle(el).animationName),
  ).toBe("none");
  await page.screenshot({
    path: path.join(out, "synthetic-reduced-motion.png"),
    fullPage: true,
  });
});
test("backend unavailable has a clear retry action", async ({ page }) => {
  await page.route("**/api/v1/**", (r) => r.abort());
  await page.goto("/samples");
  await expect(page.locator(".notice.error[role=alert]")).toContainText(
    "Backend unavailable",
  );
  await expect(
    page.getByRole("button", { name: "Retry connection" }),
  ).toBeVisible();
  await page.screenshot({
    path: path.join(out, "backend-unavailable.png"),
    fullPage: true,
  });
});
