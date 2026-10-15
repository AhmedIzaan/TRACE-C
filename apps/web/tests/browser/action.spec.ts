import { test, expect } from "@playwright/test";
import fs from "node:fs";
import type { Stage } from "../../lib/types";
import path from "node:path";

test("real single-click bounded pipeline, source workspace and separate history", async ({
  page,
  context,
}) => {
  test.setTimeout(480000);
  const out = path.resolve(
    process.env.TRACE_C_QA_OUTPUT || "../../outputs/demo_action_fix_01/browser",
  );
  if (fs.existsSync(out)) throw new Error("Fresh browser output required");
  fs.mkdirSync(out, { recursive: true, mode: 0o700 });
  await context.route("**/*", (r) =>
    ["localhost", "127.0.0.1"].includes(new URL(r.request().url()).hostname)
      ? r.continue()
      : r.abort(),
  );
  await page.setViewportSize({ width: 1440, height: 1000 });
  await page.goto("/samples");
  await expect(page.locator(".sample-card")).toHaveCount(5);
  const library = await page.request.get(
    "http://localhost:8000/api/v1/datasets",
  );
  const ids: string[] = [];
  for (const dataset of (await library.json()).datasets) {
    const response = await page.request.get(
      `http://localhost:8000/api/v1/datasets/${dataset.dataset_id}/samples`,
    );
    ids.push(
      ...(await response.json()).samples.map(
        (s: { sample_id: string }) => s.sample_id,
      ),
    );
  }
  const visible = [];
  for (const id of ids) {
    await page.goto("/samples/" + id);
    await expect(
      page.getByRole("button", {
        name: "Run Extraction Pipeline",
        exact: true,
      }),
    ).toBeVisible();
    await expect(page.locator(".page-canvas image")).toHaveAttribute(
      "href",
      /source-page\/image/,
    );
    await expect
      .poll(() =>
        page
          .locator(".page-canvas image")
          .evaluate((el) => (el as SVGImageElement).href.baseVal),
      )
      .not.toBe("");
    await page.getByRole("button", { name: "Fit page", exact: true }).click();
    await page.screenshot({
      path: path.join(out, id + "-desktop.png"),
      fullPage: true,
    });
    await page.setViewportSize({ width: 390, height: 844 });
    await expect(
      page.getByRole("button", {
        name: "Run Extraction Pipeline",
        exact: true,
      }),
    ).toBeVisible();
    expect(
      await page.evaluate(
        () => document.documentElement.scrollWidth <= innerWidth,
      ),
    ).toBeTruthy();
    visible.push({ sample_id: id, desktop_action: true, mobile_action: true });
    await page.setViewportSize({ width: 1440, height: 1000 });
  }
  const sample = "curated-sample-b3598d84656d6f9b53a5739b";
  await page.goto("/samples/" + sample);
  await expect(
    page.getByRole("button", { name: "Run Extraction Pipeline", exact: true }),
  ).toBeVisible();
  const source = await (
    await page.request.get(
      `http://localhost:8000/api/v1/samples/${sample}/source-page`,
    )
  ).json();
  expect(source.page_number).toBe(23);
  expect(source.rotation).toBe(270);
  expect(source.crop_bbox_pdf).toEqual([328, 346, 398, 404]);
  await expect(page.locator(".page-canvas .registered-outline")).toBeVisible();
  await page.screenshot({
    path: path.join(out, "01-before-extraction.png"),
    fullPage: true,
  });
  const submitted = page.waitForResponse(
    (r) =>
      r.request().method() === "POST" &&
      r.url().includes("/api/v1/extractions?execution=new_attempt"),
  );
  await page
    .getByRole("button", { name: "Run Extraction Pipeline", exact: true })
    .click();
  const response = await submitted;
  expect(response.status()).toBe(202);
  expect(response.request().postDataJSON()).toEqual({ sample_id: sample });
  const job = await response.json();
  expect(job.reused).toBe(false);
  expect(job.execution_intent).toBe("NEW_EXTRACTION_ATTEMPT");
  expect(job.planned_stages.structural).toContain("GEMINI_VISUAL");
  await expect(
    page.getByRole("button", { name: "Extraction in Progress…" }),
  ).toBeDisabled();
  await page.screenshot({
    path: path.join(out, "02-job-started.png"),
    fullPage: true,
  });
  const states = [];
  const deadline = Date.now() + 320000;
  let current = job;
  let readerShot = false;
  while (Date.now() < deadline) {
    current = await (
      await page.request.get(
        `http://localhost:8000/api/v1/extractions/${job.job_id}`,
      )
    ).json();
    states.push(current);
    if (
      !readerShot &&
      Object.values((current.stage_progress || {}) as Record<string, Stage[]>)
        .flat()
        .some((s: Stage) => s.stage === "PADDLE_OCR" && s.status === "RUNNING")
    ) {
      await page.screenshot({
        path: path.join(out, "03-real-ocr-running.png"),
        fullPage: true,
      });
      readerShot = true;
    }
    if (
      ["COMPLETED", "PARTIAL", "FAILED", "CANCELLED"].includes(current.status)
    )
      break;
    await page.waitForTimeout(3000);
  }
  expect(["COMPLETED", "PARTIAL"]).toContain(current.status);
  await expect(
    page.getByRole("tab", { name: "Reader observations" }),
  ).toBeVisible({ timeout: 90000 });
  await expect(
    page.getByRole("button", { name: "Run Extraction Pipeline", exact: true }),
  ).toBeEnabled({ timeout: 90000 });
  await page.screenshot({
    path: path.join(out, "04-current-results.png"),
    fullPage: true,
  });
  const resultResponse = await page.request.get(
    `http://localhost:8000/api/v1/extractions/${job.job_id}/results`,
  );
  expect(resultResponse.status()).toBe(200);
  const result = await resultResponse.json();
  expect(result.cloud_requests).toBe(0);
  const side = result.sides.structural;
  const primary = side.stages.find((s: Stage) => s.stage === "PADDLE_OCR");
  const secondary = side.stages.find(
    (s: Stage) => s.stage === "DOCTR_VERIFICATION",
  );
  expect(primary.execution_kind).toBe("FRESH_INFERENCE");
  expect(secondary.execution_kind).toBe("FRESH_INFERENCE");
  expect(side.primary_observations.length).toBeGreaterThan(0);
  expect(side.secondary_observations.length).toBeGreaterThan(0);
  expect(
    side.stages.find((s: Stage) => s.stage === "GEMINI_VISUAL").status,
  ).toBe("NOT_AUTHORIZED");
  expect(side.visual_proposals).toEqual([]);
  expect(side.engineering_verified).toBe(false);
  expect(side.source.document_sha256).toBe(source.document_sha256);
  await page.getByRole("tab", { name: "Reader observations" }).click();
  await page.getByRole("tab", { name: /PaddleOCR \(/ }).click();
  await page.locator(".reading-card").first().click();
  await expect(page.locator(".crop-canvas .observation-outline")).toBeVisible();
  await page.screenshot({
    path: path.join(out, "05-reader-comparison.png"),
    fullPage: true,
  });
  await page.setViewportSize({ width: 390, height: 844 });
  await page.getByRole("button", { name: "Evidence", exact: true }).click();
  await page.screenshot({
    path: path.join(out, "06-mobile-results.png"),
    fullPage: true,
  });
  await page.getByRole("button", { name: "Source", exact: true }).click();
  await page.getByRole("button", { name: "Fit page", exact: true }).click();
  await page.screenshot({
    path: path.join(out, "07-mobile-source.png"),
    fullPage: true,
  });
  await page.setViewportSize({ width: 1440, height: 1100 });
  await page.goto("/jobs/job-fa670b7af5600328c6128a2b");
  await expect(
    page.getByRole("tab", { name: "Reader observations" }),
  ).toBeVisible({ timeout: 120000 });
  await expect(
    page.getByText("Historical pilot / saved artifact"),
  ).toBeVisible();
  await expect(
    page.getByRole("button", { name: "Run Extraction Pipeline", exact: true }),
  ).toBeEnabled();
  await page.getByRole("tab", { name: "Reader observations" }).click();
  await page.getByRole("tab", { name: /Gemini \(/ }).click();
  await expect(page.getByText("4.5%", { exact: true })).toBeVisible();
  await page.screenshot({
    path: path.join(out, "08-separate-historical-gemini.png"),
    fullPage: true,
  });
  fs.writeFileSync(
    path.join(out, "acceptance.json"),
    JSON.stringify(
      {
        pass: true,
        visible,
        source,
        post: {
          url: response.url(),
          body: response.request().postDataJSON(),
          http_status: response.status(),
        },
        submitted: job,
        final: current,
        states,
        result,
        real_ocr_running_screenshot: readerShot,
        cloud_requests: 0,
      },
      null,
      2,
    ),
  );
});
