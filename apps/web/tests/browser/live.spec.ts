import { test, expect } from "@playwright/test";
import fs from "node:fs";
import path from "node:path";
// Opt-in local acceptance test against authorized development artifacts, not CI fixtures.
test("real source pages, five samples, extraction and validated history", async ({
  page,
  context,
}) => {
  const output = path.resolve(
    process.env.TRACE_C_QA_OUTPUT ||
      "../../outputs/demo_frontend_validation_01",
  );
  if (fs.existsSync(output)) throw new Error("Use a fresh TRACE_C_QA_OUTPUT");
  fs.mkdirSync(output, { recursive: true, mode: 0o700 });
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(e.message));
  await context.route("**/*", (route) => {
    const u = new URL(route.request().url());
    return ["localhost", "127.0.0.1"].includes(u.hostname)
      ? route.continue()
      : route.abort();
  });
  await page.setViewportSize({ width: 1440, height: 1000 });
  await page.goto("/");
  await expect(
    page.getByRole("heading", { name: "Explore the evidence library" }),
  ).toBeVisible();
  await expect(page.getByRole("article")).toHaveCount(5);
  await page.waitForFunction(
    () =>
      Array.from(document.images).every(
        (i) => i.complete && i.naturalWidth > 0,
      ),
    {},
    { timeout: 60000 },
  );
  await page.evaluate(() => window.scrollTo(0, 0));
  await page.screenshot({
    path: path.join(output, "01-overview.png"),
    fullPage: true,
  });
  await page
    .getByRole("navigation")
    .getByRole("link", { name: "Sample library" })
    .click();
  await expect(page).toHaveURL(/\/samples$/);
  await expect(
    page.getByRole("heading", { name: "Sample library", exact: true }),
  ).toBeVisible();
  await expect(page.getByRole("article")).toHaveCount(5);
  await page.evaluate(() => window.scrollTo(0, 0));
  await page.screenshot({
    path: path.join(output, "02-library.png"),
    fullPage: true,
  });
  await page.getByLabel("Dataset", { exact: true }).selectOption("san_gabriel");
  await expect(page.getByRole("article")).toHaveCount(2);
  await page.getByLabel("Document role").selectOption("structural");
  await expect(page.getByRole("article")).toHaveCount(1);
  await page.getByRole("button", { name: "Reset filters" }).click();
  await expect(page.getByRole("article")).toHaveCount(5);
  const datasets = await (
    await page.request.get("http://localhost:8000/api/v1/datasets")
  ).json();
  const samples = [];
  for (const dataset of datasets.datasets) {
    samples.push(
      ...(
        await (
          await page.request.get(
            "http://localhost:8000/api/v1/datasets/" +
              dataset.dataset_id +
              "/samples",
          )
        ).json()
      ).samples,
    );
  }
  const checks = [];
  for (let i = 0; i < samples.length; i++) {
    const sample = samples[i];
    const role = Object.keys(sample.sides)[0];
    const side = sample.sides[role];
    const imageResponse = page.waitForResponse(
      (r) =>
        r.url().includes(sample.sample_id + "/source-page/image") &&
        r.status() === 200,
    );
    await page.goto("/samples/" + sample.sample_id);
    const overview = page.getByRole("img", {
      name:
        "Original PDF page " +
        side.page_number +
        " with registered crop highlighted",
    });
    await expect(overview).toBeVisible({ timeout: 90000 });
    await imageResponse;
    const meta = await (
      await page.request.get(
        "http://localhost:8000/api/v1/samples/" +
          sample.sample_id +
          "/source-page",
      )
    ).json();
    expect(meta.page_number).toBe(side.page_number);
    expect(meta.rotation).toBe(side.page.page_rotation_degrees);
    if (sample.sample_id === "curated-sample-b3598d84656d6f9b53a5739b") {
      expect(meta.page_number).toBe(23);
      expect(meta.rotation).toBe(270);
      expect(meta.crop_bbox_pdf).toEqual([328, 346, 398, 404]);
      expect(meta.document_sha256).toBe(
        "b706fa2a63126ad461fb95d82e80399cdd8a334f01e5e4a15008d43290eac8af",
      );
    }
    expect(meta.document_sha256).toBe(side.source.document_sha256);
    expect(meta.pixel_width * meta.pixel_height).toBeLessThanOrEqual(2000000);
    const b = side.context.crop_bbox_pdf;
    const expected = [
      [b[0], b[1]],
      [b[2], b[1]],
      [b[2], b[3]],
      [b[0], b[3]],
    ]
      .map(
        ([x, y]) =>
          `${x * meta.scale_x - meta.pixel_origin[0]},${y * meta.scale_y - meta.pixel_origin[1]}`,
      )
      .join(" ");
    await expect(overview.locator(".registered-outline")).toHaveAttribute(
      "points",
      expected,
    );
    await page.getByRole("button", { name: "Focus source region" }).click();
    await expect(page.getByText("800%", { exact: true })).toBeVisible();
    await page.getByRole("button", { name: "Fit page" }).click();
    await expect(page.getByText("100%", { exact: true })).toBeVisible();
    const canvasBox = await page.locator(".page-canvas").boundingBox();
    const pageBox = await overview.boundingBox();
    expect(pageBox!.width).toBeLessThanOrEqual(canvasBox!.width + 1);
    expect(pageBox!.height).toBeLessThanOrEqual(canvasBox!.height + 1);
    await page.evaluate(() => window.scrollTo(0, 0));
    await page.screenshot({
      path: path.join(output, `source-${i + 1}.png`),
      fullPage: true,
    });
    checks.push({
      sample_id: sample.sample_id,
      page: meta.page_number,
      rotation: meta.rotation,
      pixels: meta.pixel_width * meta.pixel_height,
      hash: meta.document_sha256,
      polygon_match: true,
    });
  }
  // Native-only standard routing: no new OCR or cloud model calls to populate the UI.
  const native = samples.find(
    (s) => s.dataset_id === "san_gabriel" && s.sides.structural,
  )!;
  await page.goto("/samples/" + native.sample_id);
  await expect(
    page.getByRole("button", { name: "Run Extraction Pipeline" }),
  ).toBeVisible({ timeout: 90000 });
  const submitted = page.waitForResponse(
    (r) =>
      r.url().split("?")[0].endsWith("/api/v1/extractions") &&
      r.request().method() === "POST",
  );
  await page.getByRole("button", { name: "Run Extraction Pipeline" }).click();
  const initial = await (await submitted).json();
  await page.evaluate(() => window.scrollTo(0, 0));
  await page.screenshot({
    path: path.join(output, "03-submitted-progress.png"),
    fullPage: true,
  });
  await expect(
    page.getByRole("button", { name: /Locate citation/ }).first(),
  ).toBeVisible({ timeout: 90000 });
  await page
    .getByRole("button", { name: /Locate citation/ })
    .first()
    .click();
  await expect(page.locator(".page-canvas .observation-outline")).toBeVisible();
  await page.evaluate(() => window.scrollTo(0, 0));
  await page.screenshot({
    path: path.join(output, "04-evidence-review.png"),
    fullPage: true,
  });
  const result = await (
    await page.request.get(
      "http://localhost:8000/api/v1/extractions/" + initial.job_id + "/results",
    )
  ).json();
  expect(result.cloud_requests).toBe(0);
  const s = result.sides.structural;
  expect(s.primary_observations).toHaveLength(0);
  expect(
    s.stages.find((x: { stage: string }) => x.stage === "PADDLE_OCR").status,
  ).toBe("SKIPPED_BY_ROUTING");
  await page.setViewportSize({ width: 390, height: 844 });
  await page.getByRole("button", { name: "Evidence", exact: true }).click();
  await expect(
    page.getByRole("heading", { name: "Evidence workspace" }),
  ).toBeVisible();
  await page.evaluate(() => window.scrollTo(0, 0));
  await page.screenshot({
    path: path.join(output, "05-mobile-evidence.png"),
    fullPage: true,
  });
  await page.getByRole("button", { name: "Source", exact: true }).click();
  await expect(
    page.getByRole("heading", { name: "Original document" }),
  ).toBeVisible();
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= window.innerWidth,
    ),
  ).toBeTruthy();
  await page.evaluate(() => window.scrollTo(0, 0));
  await page.screenshot({
    path: path.join(output, "06-mobile-source.png"),
    fullPage: true,
  });
  const jobs = await (
    await page.request.get("http://localhost:8000/api/v1/workspace/jobs")
  ).json();
  const historical = jobs.jobs.find(
    (j: { historical?: boolean; visual_proposal_count?: number }) =>
      j.historical && j.visual_proposal_count,
  );
  if (historical) {
    await page.setViewportSize({ width: 1440, height: 1100 });
    await page.goto("/jobs/" + historical.job_id);
    await expect(
      page.getByRole("tab", { name: "Reader observations" }),
    ).toBeVisible({ timeout: 90000 });
    await page.getByRole("tab", { name: "Reader observations" }).click();
    await page.getByRole("tab", { name: /Gemini \(/ }).click();
    const reading = page
      .locator(".reading-card")
      .filter({ has: page.getByText("4.5%", { exact: true }) });
    await expect(reading).toBeVisible();
    await reading.click();
    await expect(
      page.locator(".crop-canvas .observation-outline"),
    ).toBeVisible();
    await page.waitForFunction(() => {
      const p = document.querySelector(".page-canvas .observation-outline");
      const c = document.querySelector(".page-canvas");
      if (!p || !c) return false;
      const b = p.getBoundingClientRect(),
        v = c.getBoundingClientRect();
      const x = (b.left + b.right) / 2,
        y = (b.top + b.bottom) / 2;
      return x >= v.left && x <= v.right && y >= v.top && y <= v.bottom;
    });
    await page.evaluate(() => window.scrollTo(0, 0));
    await page.screenshot({
      path: path.join(output, "07-validated-gemini-history.png"),
      fullPage: true,
    });
    await page.getByRole("tab", { name: /PaddleOCR \(/ }).click();
    await expect(
      page
        .locator(".reading-card")
        .filter({ has: page.getByText("5%", { exact: true }) }),
    ).toBeVisible();
    await page.evaluate(() => window.scrollTo(0, 0));
    await page.screenshot({
      path: path.join(output, "08-ocr-reading-comparison.png"),
      fullPage: true,
    });
  }
  expect(errors).toEqual([]);
  fs.writeFileSync(
    path.join(output, "acceptance.json"),
    JSON.stringify(
      {
        checks,
        submitted: initial,
        actual_result: result,
        historical_gemini_available: !!historical,
        page_errors: errors,
        cloud_requests_from_new_job: result.cloud_requests,
      },
      null,
      2,
    ),
  );
});
