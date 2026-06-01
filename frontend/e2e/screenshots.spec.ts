import { test, expect, chromium } from "@playwright/test";

const URL = process.env.BASE_URL || "http://127.0.0.1:3000";
const OUT = process.env.SHOT_DIR || "/Users/timofei/Downloads/effigov/docs/screenshots";

async function shoot(name: string, path: string, asserts: ((p: any) => Promise<void>) | null = null) {
  const browser = await chromium.launch();
  const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 } });
  const page = await ctx.newPage();
  await page.goto(`${URL}${path}`);
  await page.waitForLoadState("networkidle");
  await page.waitForTimeout(900);
  if (asserts) await asserts(page);
  await page.screenshot({ path: `${OUT}/${name}.png`, fullPage: true });
  await browser.close();
}

test.describe("EffiGov dashboard screenshots", () => {
  test("overview (home)", async () => {
    await shoot("01-overview", "/", async (page) => {
      await expect(page.locator("text=Overview").first()).toBeVisible();
      await expect(page.locator("text=Top Routed Departments").first()).toBeVisible();
      await expect(page.locator("text=Case Types").first()).toBeVisible();
    });
  });

  test("cases list", async () => {
    await shoot("02-cases", "/cases", async (page) => {
      await expect(page.locator("text=Cases").first()).toBeVisible();
    });
  });

  test("case detail (Daniel Lurie pothole)", async () => {
    const backendUrl = process.env.NEXT_PUBLIC_BACKEND_URL || "http://127.0.0.1:8000";
    const r = await fetch(`${backendUrl}/cases?q=Daniel`);
    const list = (await r.json()) as { id: number }[];
    const id = list[0]?.id ?? 1;
    await shoot("03-case-detail", `/cases/${id}`, async (page) => {
      await expect(page.locator("text=Transcript").first()).toBeVisible();
      await expect(page.locator("text=Incident Location").first()).toBeVisible();
      await expect(page.locator("text=Caller Info").first()).toBeVisible();
    });
  });

  test("triage board", async () => {
    await shoot("06-triage", "/triage", async (page) => {
      await expect(page.locator("text=Triage Board").first()).toBeVisible();
    });
  });

  test("integrations", async () => {
    await shoot("07-integrations", "/integrations", async (page) => {
      await expect(page.locator("text=Integrations").first()).toBeVisible();
      await expect(page.locator("text=System health").first()).toBeVisible();
    });
  });

  test("settings", async () => {
    await shoot("08-settings", "/settings", async (page) => {
      await expect(page.locator("text=Settings").first()).toBeVisible();
      await expect(page.locator("text=Voice agent").first()).toBeVisible();
    });
  });

  test("start call", async () => {
    await shoot("09-call", "/call");
  });
});
