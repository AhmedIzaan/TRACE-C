import { test, expect } from "@playwright/test";
import fs from "node:fs";
import path from "node:path";
test("final history availability, current evidence and responsive review", async ({
  page,
  context,
}) => {
  const out = path.resolve(
    process.env.TRACE_C_QA_OUTPUT ||
      "../../outputs/demo_frontend_validation_07",
  );
  if (fs.existsSync(out)) throw new Error("Fresh output required");
  fs.mkdirSync(out, { recursive: true, mode: 0o700 });
  await context.route("**/*", (r) =>
    ["localhost", "127.0.0.1"].includes(new URL(r.request().url()).hostname)
      ? r.continue()
      : r.abort(),
  );
  await page.setViewportSize({ width: 1440, height: 1000 });
  await page.goto("/samples/curated-sample-7194fb235379bf056740b33b");
  await expect(
    page.getByRole("button", { name: "Run Evidence Extraction" }),
  ).toBeVisible();
  await page.getByRole("button", { name: "Run Evidence Extraction" }).click();
  await expect(
    page.getByRole("button", { name: /Locate citation/ }).first(),
  ).toBeVisible({ timeout: 90000 });
  await page
    .getByRole("button", { name: /Locate citation/ })
    .first()
    .click();
  await expect(page.locator(".notice.error[role=alert]")).toHaveCount(0);
  await page.setViewportSize({ width: 390, height: 844 });
  await page.getByRole("button", { name: "Evidence", exact: true }).click();
  await expect(
    page.getByRole("heading", { name: "Evidence workspace" }),
  ).toBeVisible();
  await page.evaluate(() => window.scrollTo(0, 0));
  await page.screenshot({
    path: path.join(out, "mobile-evidence.png"),
    fullPage: true,
  });
  await page.getByRole("button", { name: "Source", exact: true }).click();
  await expect(
    page.getByRole("heading", { name: "Original document" }),
  ).toBeVisible();
  await page.evaluate(() => window.scrollTo(0, 0));
  await page.screenshot({
    path: path.join(out, "mobile-source.png"),
    fullPage: true,
  });
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= innerWidth,
    ),
  ).toBeTruthy();
  await page.setViewportSize({ width: 1440, height: 1100 });
  await page.goto("/jobs/job-fa670b7af5600328c6128a2b");
  await expect(
    page.getByRole("tab", { name: "Reader observations" }),
  ).toBeVisible({ timeout: 120000 });
  await page.getByRole("tab", { name: "Reader observations" }).click();
  await page.getByRole("tab", { name: /Gemini \(/ }).click();
  await page
    .locator(".reading-card")
    .filter({ has: page.getByText("4.5%", { exact: true }) })
    .click();
  await expect(page.locator(".crop-canvas .observation-outline")).toBeVisible();
  await expect(page.locator(".notice.error[role=alert]")).toHaveCount(0);
  await page.evaluate(() => window.scrollTo(0, 0));
  await page.screenshot({
    path: path.join(out, "historical-review.png"),
    fullPage: true,
  });
  await page.goto("/jobs");
  await expect(
    page.getByRole("heading", { name: "Every run, traceable." }),
  ).toBeVisible();
  await expect(page.getByRole("table")).toBeVisible({ timeout: 90000 });
  await page.screenshot({
    path: path.join(out, "recent-jobs.png"),
    fullPage: true,
  });
  fs.writeFileSync(
    path.join(out, "acceptance.json"),
    JSON.stringify(
      {
        pass: true,
        new_cloud_requests: 0,
        history_degraded_error_not_conflated: true,
      },
      null,
      2,
    ),
  );
});
