import { test, expect, chromium } from "@playwright/test";

const URL = process.env.BASE_URL || "http://127.0.0.1:3000";
const OUT = "/Users/timofei/Downloads/effigov/docs/screenshots";

test("evidence: Sarah Mitchell case visible on dashboard after voice sim", async () => {
  const backendUrl = process.env.NEXT_PUBLIC_BACKEND_URL || "http://127.0.0.1:8000";
  const r = await fetch(`${backendUrl}/cases?q=Sarah`);
  const list = (await r.json()) as { id: number; caller_name: string }[];
  const sarah = list.find(c => c.caller_name?.toLowerCase().includes("sarah mitchell"));
  expect(sarah, "Sarah Mitchell case from voice sim must exist").toBeTruthy();

  const browser = await chromium.launch();
  const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 } });
  const page = await ctx.newPage();
  await page.goto(`${URL}/cases/${sarah!.id}`);
  await page.waitForLoadState("networkidle");
  await page.waitForTimeout(1500);
  await expect(page.locator("text=Caller Info").first()).toBeVisible();
  await expect(page.getByText("Sarah Mitchell").first()).toBeVisible();
  await page.screenshot({ path: `${OUT}/04-voice-sim-result.png`, fullPage: true });

  // Also a screenshot of the cases list with this new case present
  await page.goto(`${URL}/cases?q=Sarah`);
  await page.waitForLoadState("networkidle");
  await page.waitForTimeout(800);
  await page.screenshot({ path: `${OUT}/05-cases-search-sarah.png`, fullPage: true });

  await browser.close();
});
