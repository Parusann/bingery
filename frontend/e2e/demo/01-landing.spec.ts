import { test, expect } from "@playwright/test";
import { pause } from "./_helpers";

test("01 — Landing recommendations, taste model, and community", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByRole("heading", { name: /Discover what/i })).toBeVisible();
  const card = page.getByRole("region", { name: "Featured recommendation" });
  await card.getByRole("button", { name: "Show another" }).click();
  await pause(page, 1200);
  for (const name of ["Top rated", /A taste model/, "Rate, track and find anime", "Community testimonials"]) {
    await page.getByRole("region", { name }).scrollIntoViewIfNeeded();
    await pause(page, 1200);
  }
  await page.getByRole("contentinfo").scrollIntoViewIfNeeded();
  await pause(page, 1200);
  await page.evaluate(() => window.scrollTo({ top: 0, behavior: "smooth" }));
  await pause(page, 1200);
});
