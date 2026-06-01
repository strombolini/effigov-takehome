import { test, expect, chromium } from "@playwright/test";

const URL = process.env.BASE_URL || "http://127.0.0.1:3000";
const BACKEND = process.env.NEXT_PUBLIC_BACKEND_URL || "http://127.0.0.1:8000";
const OUT = "/Users/timofei/Downloads/effigov/docs/screenshots";

test.setTimeout(60_000);

test("triage board map renders with cases pinned and a live pulse", async () => {
  // Seed two known SF addresses + flip one of them live so the pulse animation
  // shows up in the screenshot.
  const r1 = await fetch(`${BACKEND}/cases`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      caller_name: "Live Map Demo",
      phone: "415-555-0101",
      issue_type: "broken streetlight",
      description: "broken streetlight",
      address: "Folsom and 4th Street, San Francisco",
      department: "Public Works",
    }),
  });
  const live = await r1.json();
  await fetch(`${BACKEND}/cases/${live.id}/call_started`, { method: "POST" });

  try {
    const browser = await chromium.launch();
    const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 } });
    const page = await ctx.newPage();
    await page.goto(`${URL}/triage`, { waitUntil: "domcontentloaded" });
    // Allow Nominatim geocoding + Leaflet tiles to finish. networkidle never
    // settles because tiles keep streaming as the map loads.
    await page.waitForTimeout(4500);
    await expect(page.locator("text=Triage Board").first()).toBeVisible();
    await expect(page.locator("text=Active map").first()).toBeVisible();
    await page.screenshot({ path: `${OUT}/13-triage-map.png`, fullPage: false });
    await browser.close();
  } finally {
    await fetch(`${BACKEND}/cases/${live.id}/call_ended`, { method: "POST" }).catch(() => {});
  }
});
