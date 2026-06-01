import { test, expect, chromium } from "@playwright/test";

const URL = process.env.BASE_URL || "http://127.0.0.1:3000";
const OUT = "/Users/timofei/Downloads/effigov/docs/screenshots";

test("admin can manually create a case from the Cases page", async () => {
  const browser = await chromium.launch();
  const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 } });
  const page = await ctx.newPage();
  await page.goto(`${URL}/cases`);
  await page.waitForLoadState("networkidle");

  // Open the modal.
  await page.getByRole("button", { name: /new case/i }).click();
  await expect(page.getByRole("heading", { name: "New case" })).toBeVisible();

  // Capture the modal for the README.
  await page.screenshot({ path: `${OUT}/12-new-case-modal.png`, fullPage: true });

  // Fill only some fields to prove partial input works.
  const unique = `Walkin ${Date.now()}`;
  await page.getByPlaceholder(/e\.g\. Daniel Lurie/i).fill(unique);
  await page.getByPlaceholder(/pothole, missed trash/i).fill("counter inquiry");

  await page.getByRole("button", { name: "Create case" }).click();

  // Modal closes, and the row appears live in the table without a page refresh.
  await expect(page.getByRole("heading", { name: "New case" })).not.toBeVisible();
  await expect(page.getByText(unique)).toBeVisible();

  await browser.close();
});
