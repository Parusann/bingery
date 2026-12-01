import { test, expect } from "@playwright/test";

test("the browser tab shows Bingery's title and Star Gaze mark on a deep link", async ({ page }) => {
  await page.goto("/discover");
  await expect(page).toHaveTitle("Bingery — Anime Discovery");
  const icon = page.locator('link[rel="icon"][type="image/svg+xml"]');
  await expect(icon).toHaveAttribute("href", "/star-gaze.svg");
  await expect(page.locator(".brand-mark")).toHaveAttribute("src", "/star-gaze.svg");
  const response = await page.request.get("/star-gaze.svg");
  expect(response.ok()).toBeTruthy();
  expect(response.headers()["content-type"]).toContain("image/svg+xml");
});

test("restored landing connects recommendations, catalog, guide and invite form", async ({ page }) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.goto("/");
  await expect(page.getByRole("heading", { name: /Discover what/i })).toBeVisible();
  await expect(page.getByRole("link", { name: "Start browsing" })).toHaveAttribute("href", "/discover");
  await expect(page.locator(".landing-actions").getByRole("link", { name: "Ask the guide" })).toHaveAttribute("href", "/chat");
  const pick = page.getByRole("region", { name: "Featured recommendation" });
  await expect(pick.getByRole("heading")).toHaveText("Spirited Away");
  await pick.getByRole("button", { name: "Why?" }).click();
  await expect(pick.getByRole("button", { name: "Why?" })).toHaveAttribute("aria-expanded", "false");
  await pick.getByRole("button", { name: "Show another" }).click();
  await expect(pick.getByRole("heading")).toHaveText("Castle in the Sky");
  await pick.getByRole("button", { name: "Dismiss this recommendation" }).click();
  await expect(pick.getByRole("heading")).toHaveText("Spirited Away");
  await expect(pick.getByRole("link", { name: "Sign in to save to watchlist" })).toHaveAttribute("href", "/auth");
  await pick.getByRole("link", { name: "Open anime details" }).click();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Spirited Away");
  await page.goBack();
  await page.getByRole("region", { name: "Top rated" }).getByRole("link", { name: "Castle in the Sky" }).click();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Castle in the Sky");
  await page.goBack();
  await page.getByLabel("Email address", { exact: true }).fill("landing-test@example.test");
  await page.getByRole("button", { name: "Request invite" }).click();
  await expect(page.locator("#waitlist").getByRole("status")).toContainText(/list/i);
  await page.reload();
  await page.getByLabel("Email address", { exact: true }).fill("landing-test@example.test");
  await page.getByRole("button", { name: "Request invite" }).click();
  await expect(page.locator("#waitlist").getByRole("status")).toContainText(/already/i);
  await page.keyboard.press("Control+k");
  const search = page.getByRole("dialog", { name: "Search Bingery" });
  await search.getByRole("textbox").fill("Castle");
  await search.getByRole("textbox").press("Enter");
  await expect(page).toHaveURL(/\/discover\?q=Castle$/);
});

test("the taste robot moves and respects reduced motion", async ({ page }) => {
  await page.emulateMedia({ reducedMotion: "no-preference" });
  await page.goto("/");
  const robot = page.locator(".taste-robot img");
  await robot.scrollIntoViewIfNeeded();
  const loadedImage = () => robot.evaluate(async (image: HTMLImageElement) => {
    await image.decode();
    return image.currentSrc;
  });
  await expect.poll(loadedImage).toContain("taste-robot-motion");
  const cornerAlpha = await robot.evaluate((image: HTMLImageElement) => {
    const context = document.createElement("canvas").getContext("2d")!;
    context.drawImage(image, 0, 0);
    return context.getImageData(0, 0, 1, 1).data[3];
  });
  expect(cornerAlpha).toBe(0);
  const firstFrame = await robot.screenshot();
  await expect.poll(async () => firstFrame.equals(await robot.screenshot())).toBe(false);
  await page.emulateMedia({ reducedMotion: "reduce" });
  await expect.poll(loadedImage).not.toContain("taste-robot-motion");
  await expect(robot).toBeVisible();
});

test("discover loads grid", async ({ page }) => {
  await page.goto("/discover");
  await expect(page.getByRole("heading", { name: "Discover" })).toBeVisible();
});

test("seasonal offers signed-out visitors access to their account", async ({ page }) => {
  await page.goto("/seasonal");
  await expect(page.getByRole("heading", { name: "Sign in to browse the season" })).toBeVisible();
});

test("collections shows sign-in gate when logged out", async ({ page }) => {
  await page.goto("/collections");
  await expect(
    page.getByRole("heading", { name: /Sign in to build/i })
  ).toBeVisible();
});

test("stats shows sign-in gate when logged out", async ({ page }) => {
  await page.goto("/stats");
  await expect(
    page.getByRole("heading", { name: /Sign in for your stats/i })
  ).toBeVisible();
});

test("404 path navigates to landing", async ({ page }) => {
  await page.goto("/does-not-exist");
  await expect(page).toHaveURL(/\/$/);
});

test("desktop navigation uses its available width on inner pages", async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto("/for-you");
  const nav = page.getByRole("navigation", { name: "Main navigation" });
  await expect(nav.getByRole("link")).toHaveCount(10);
  await expect(nav.getByRole("button", { name: "More" })).toHaveCount(0);
  await nav.getByRole("link", { name: "Discover" }).click();
  const sort = page.getByRole("combobox", { name: "Sort by" });
  await sort.click();
  await page.getByRole("option", { name: "Most episodes" }).click();
  await expect(page).toHaveURL(/sort=episodes/);
  await expect(sort).toBeFocused();
  await page.setViewportSize({ width: 800, height: 900 });
  await nav.getByRole("button", { name: "More" }).click();
  await page.getByRole("dialog", { name: "More" }).getByRole("link", { name: "Activity" }).click();
  await expect(page).toHaveURL(/\/activity$/);
});

test("mobile navigation restores focus and keeps the layout inside the viewport", async ({ page }) => {
  await page.setViewportSize({ width: 375, height: 812 });
  await page.goto("/");
  await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
  const more = page.getByRole("button", { name: "More", exact: true });
  await more.click();
  const dialog = page.getByRole("dialog", { name: "More", exact: true });
  await expect(dialog).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(more).toBeFocused();
  await more.click();
  await dialog.getByRole("link", { name: "Collections" }).click();
  await expect(page.getByRole("heading", { name: "Sign in to build collections" })).toBeVisible();
  await page.getByRole("main").getByRole("link", { name: "Sign in", exact: true }).click();
  await expect(page).toHaveURL(/\/auth$/);
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
});

test("invalid schedule dates recover and signed-out pages skip private data requests", async ({ page }) => {
  const privateRequests: string[] = [];
  page.on("request", (r) => {
    if (/\/api\/(?:schedule\/week|collections)(?:\?|$)/.test(r.url())) privateRequests.push(r.url());
  });
  await page.goto("/schedule?week=garbage&lang=invalid");
  await expect(page.getByRole("heading", { name: "Sign in to see the schedule" })).toBeVisible();
  await expect(page).toHaveURL(/week=\d{4}-\d{2}-\d{2}&lang=both/);
  await page.goto("/collections");
  await expect(page.getByRole("heading", { name: "Sign in to build collections" })).toBeVisible();
  expect(privateRequests).toEqual([]);
});

test("guide retries a failed message and sends each turn to the provider once", async ({ page }) => {
  const requests: { message: string; conversation: { role: string; content: string }[] }[] = [];
  await page.route("**/api/chat/message", (route) => {
    requests.push(route.request().postDataJSON());
    return requests.length === 1
      ? route.fulfill({ status: 503, json: { error: "Try again later.", stop_reason: "provider_unavailable" } })
      : route.fulfill({ json: { response: "Try a mystery series." } });
  });
  await page.goto("/chat");
  const composer = page.getByRole("textbox", { name: "Message the guide" });
  await composer.fill("Recommend a mystery.");
  await page.getByRole("button", { name: "Send", exact: true }).click();
  await expect(page.getByText("Taste guide is offline")).toBeVisible();
  await page.getByRole("button", { name: "Retry message" }).click();
  await expect(page.getByRole("log").getByText("Try a mystery series.")).toBeVisible();
  await expect(page.getByRole("log").getByText("Recommend a mystery.", { exact: true })).toHaveCount(1);
  await composer.fill("A shorter one?");
  await page.getByRole("button", { name: "Send", exact: true }).click();
  await expect(page.getByRole("log").getByText("Try a mystery series.")).toHaveCount(2);
  expect(requests[0].conversation).toEqual([]);
  expect(requests[1]).toEqual(requests[0]);
  expect(requests[2].conversation).toEqual([
    { role: "user", content: "Recommend a mystery." },
    { role: "assistant", content: "Try a mystery series." },
  ]);
});
