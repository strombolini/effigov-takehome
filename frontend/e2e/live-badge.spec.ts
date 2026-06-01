import { test, expect, chromium } from "@playwright/test";

const URL = process.env.BASE_URL || "http://127.0.0.1:3000";
const BACKEND = process.env.NEXT_PUBLIC_BACKEND_URL || "http://127.0.0.1:8000";
const OUT = "/Users/timofei/Downloads/effigov/docs/screenshots";

test("LIVE pill renders on a case with an active call", async () => {
  // Seed a case + mark it as having an active live call (bypasses LiveKit for
  // the screenshot; the real voice path is covered by the Python voice tests).
  const r = await fetch(`${BACKEND}/cases`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      caller_name: "Live Demo Caller",
      phone: "(415) 555-LIVE",
      issue_type: "active call demo",
      address: "City Hall",
      department: "Public Works",
    }),
  });
  const seed = await r.json();
  await fetch(`${BACKEND}/cases/${seed.id}/call_started`, { method: "POST" });

  try {
    const browser = await chromium.launch();
    const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 } });
    const page = await ctx.newPage();
    await page.goto(`${URL}/cases`);
    await page.waitForLoadState("networkidle");
    await page.waitForTimeout(800);
    await expect(page.getByText("Live Demo Caller").first()).toBeVisible();
    const row = page.locator("tr", { hasText: "Live Demo Caller" });
    await expect(row.getByText("Live", { exact: true })).toBeVisible();
    // Full-page screenshot for the README.
    await page.screenshot({ path: `${OUT}/10-live-pill.png`, fullPage: true });
    // Cropped close-up: zoom into the table header + first few rows so the
    // pulsing pill is unmistakable.
    const table = page.locator("table").first();
    await table.screenshot({ path: `${OUT}/11-live-pill-closeup.png` });
    await browser.close();
  } finally {
    await fetch(`${BACKEND}/cases/${seed.id}/call_ended`, { method: "POST" }).catch(() => {});
  }
});
