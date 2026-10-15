import { test, expect } from "@playwright/test";
import fs from "node:fs";
import path from "node:path";
import type { Stage } from "../../lib/types";
test("resume the actual interrupted OCR job without repeating inference, then review separate history", async ({
  page,
  context,
}) => {
  test.setTimeout(300000);
  const job = process.env.TRACE_C_QA_EXISTING_JOB;
  if (!job)
    throw new Error(
      "Explicit existing job required; this test never creates another OCR job",
    );
  const out = path.resolve(
    process.env.TRACE_C_QA_OUTPUT ||
      "../../outputs/demo_action_fix_01/recovery",
  );
  if (fs.existsSync(out)) throw new Error("Fresh recovery output required");
  fs.mkdirSync(out, { recursive: true, mode: 0o700 });
  await context.route("**/*", (r) =>
    ["localhost", "127.0.0.1"].includes(new URL(r.request().url()).hostname)
      ? r.continue()
      : r.abort(),
  );
  await page.setViewportSize({ width: 1440, height: 1100 });
  await page.goto("/jobs/" + job);
  await expect(
    page.getByRole("button", { name: "Run Extraction Pipeline", exact: true }),
  ).toBeVisible({ timeout: 90000 });
  if (process.env.TRACE_C_QA_OBSERVE_ONLY !== "1") {
    await expect(
      page.getByRole("button", { name: "Resume supported work" }),
    ).toBeVisible({ timeout: 90000 });
    await page.screenshot({
      path: path.join(out, "01-failed-job-with-partial-readers.png"),
      fullPage: true,
    });
    const response = page.waitForResponse(
      (r) =>
        r.request().method() === "POST" &&
        r.url().endsWith("/" + job + "/resume"),
    );
    await page.getByRole("button", { name: "Resume supported work" }).click();
    expect((await response).status()).toBe(202);
  }
  const states = [];
  let state;
  const deadline = Date.now() + 180000;
  while (Date.now() < deadline) {
    state = await (
      await page.request.get("http://localhost:8000/api/v1/extractions/" + job)
    ).json();
    states.push(state);
    if (["COMPLETED", "PARTIAL", "FAILED", "CANCELLED"].includes(state.status))
      break;
    await page.waitForTimeout(2000);
  }
  expect(["COMPLETED", "PARTIAL"]).toContain(state.status);
  await expect(
    page.getByRole("tab", { name: "Reader observations" }),
  ).toBeVisible({ timeout: 90000 });
  const r = await page.request.get(
    "http://localhost:8000/api/v1/extractions/" + job + "/results",
  );
  expect(r.status()).toBe(200);
  const result = await r.json();
  const side = result.sides.structural;
  expect(result.cloud_requests).toBe(0);
  expect(side.fresh_reader_calls).toBe(0);
  for (const name of ["PADDLE_OCR", "DOCTR_VERIFICATION"])
    expect(
      side.stages.find((s: Stage) => s.stage === name).execution_kind,
    ).toBe("COMPATIBLE_INFERENCE_CACHE");
  expect(
    side.stages.find((s: Stage) => s.stage === "GEMINI_VISUAL").status,
  ).toBe("NOT_AUTHORIZED");
  expect(side.visual_proposals).toHaveLength(0);
  await page.screenshot({
    path: path.join(out, "02-resumed-completed-results.png"),
    fullPage: true,
  });
  await page.getByRole("tab", { name: "Reader observations" }).click();
  await page.getByRole("tab", { name: /PaddleOCR \(/ }).click();
  await page.locator(".reading-card").first().click();
  await expect(page.locator(".crop-canvas .observation-outline")).toBeVisible();
  await page.screenshot({
    path: path.join(out, "03-current-reader-comparison.png"),
    fullPage: true,
  });
  await page.setViewportSize({ width: 390, height: 844 });
  await page.getByRole("button", { name: "Evidence", exact: true }).click();
  await page.screenshot({
    path: path.join(out, "04-mobile-current-job.png"),
    fullPage: true,
  });
  await page.getByRole("button", { name: "Source", exact: true }).click();
  await page.getByRole("button", { name: "Fit page", exact: true }).click();
  await page.screenshot({
    path: path.join(out, "05-mobile-original-source.png"),
    fullPage: true,
  });
  await expect(
    page.getByRole("button", { name: "Run Extraction Pipeline", exact: true }),
  ).toBeEnabled();
  await page.setViewportSize({ width: 1440, height: 1100 });
  await page.goto("/jobs/job-fa670b7af5600328c6128a2b");
  await expect(page.getByText("Historical pilot / saved artifact")).toBeVisible(
    { timeout: 120000 },
  );
  await expect(
    page.getByRole("tab", { name: "Reader observations" }),
  ).toBeVisible({ timeout: 120000 });
  await page.getByRole("tab", { name: "Reader observations" }).click();
  await page.getByRole("tab", { name: /Gemini \(/ }).click();
  await expect(page.getByText("4.5%", { exact: true })).toBeVisible();
  await page.screenshot({
    path: path.join(out, "06-separate-validated-historical-gemini.png"),
    fullPage: true,
  });
  fs.writeFileSync(
    path.join(out, "acceptance.json"),
    JSON.stringify(
      {
        pass: true,
        job_id: job,
        resumed: true,
        states,
        result,
        cloud_requests: 0,
      },
      null,
      2,
    ),
  );
});
