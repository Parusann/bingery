import { expect, test } from "@playwright/test";

test("the comparison title is a reference link and the picks are different anime", async ({ page }) => {
  await page.goto("/chat");
  const composer = page.getByRole("textbox", { name: "Message the guide" });
  await composer.fill("I want something like Spirited Away");
  await composer.press("Enter");
  const conversation = page.getByRole("log", { name: "Conversation" });
  const reference = conversation.getByText("Based on", { exact: false }).getByRole("link", { name: "Spirited Away" });
  await expect(reference).toBeVisible();
  await expect(conversation.getByRole("link", { name: /Spirited Away/ })).toHaveCount(1);
  await expect(conversation.getByRole("link", { name: /Castle in the Sky/ })).toBeVisible();
  await expect(conversation.locator("strong")).toHaveText(["Castle in the Sky"]);
});

test("returning from a Guide recommendation preserves the conversation and unsent drafts", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  const prompt = "Suggest a hand-drawn fantasy movie.";
  const nextMessage = "Is there another movie like it?";
  const comment = "I liked the description of the spirit world.";
  let chatRequests = 0;
  let feedbackWrites = 0;
  page.on("request", (request) => {
    const path = new URL(request.url()).pathname;
    if (path === "/api/chat/message" && request.method() === "POST") chatRequests++;
    if (path === "/api/chat/feedback" && request.method() === "PUT") feedbackWrites++;
  });

  await page.goto("/chat");
  const composer = page.getByRole("textbox", { name: "Message the guide" });
  const conversation = page.getByRole("log", { name: "Conversation" });
  const recommendation = conversation.getByRole("link", { name: /Spirited Away/ });
  const form = conversation.getByRole("form", { name: "Feedback on this reply" });
  const back = page.getByRole("button", { name: "Back to chat" });
  const title = page.getByRole("heading", { level: 1, name: "Spirited Away" });

  await composer.fill(prompt);
  await page.getByRole("button", { name: "Send", exact: true }).click();
  await conversation.getByRole("button", { name: "Like this reply", exact: true }).click();
  await expect(conversation.getByText("Rating saved", { exact: true })).toBeVisible();
  await form.getByText("Matched my taste", { exact: true }).click();
  await form.getByRole("textbox").fill(comment);
  await composer.fill(nextMessage);
  await recommendation.focus();
  await page.keyboard.press("Enter");
  await expect(title).toBeVisible();
  await expect(back).toBeFocused();
  await expect(back).toBeInViewport();
  const returnBounds = (await back.boundingBox())!;
  const titleBounds = (await title.boundingBox())!;
  expect(returnBounds.y + returnBounds.height).toBeLessThanOrEqual(titleBounds.y);
  expect(returnBounds.x).toBeLessThanOrEqual(titleBounds.x);

  async function expectConversation() {
    await expect(page).toHaveURL(/\/chat$/);
    await expect(conversation.getByText(prompt, { exact: true })).toHaveCount(1);
    await expect(conversation).toContainText("Try Spirited Away for its hand-drawn spirit world and quiet moments.");
    await expect(recommendation).toHaveCount(1);
    await expect(composer).toHaveValue(nextMessage);
    await expect(form.getByLabel("Matched my taste")).toBeChecked();
    await expect(form.getByRole("textbox")).toHaveValue(comment);
    expect(chatRequests).toBe(1);
    expect(feedbackWrites).toBe(1);
  }

  await page.keyboard.press("Enter");
  await expectConversation();
  await expect(recommendation).toBeFocused();
  await recommendation.click();
  await expect(title).toBeVisible();
  await page.goBack();
  await expectConversation();
  await page.goForward();
  await expect(title).toBeVisible();
  await back.click();
  await expectConversation();

  // The restored draft still saves against the reply issued before navigation.
  const saved = page.waitForResponse((response) =>
    response.url().endsWith("/api/chat/feedback") && response.request().method() === "PUT"
  );
  await form.getByRole("button", { name: "Save feedback" }).click();
  expect(await (await saved).json()).toEqual({ rating: "like", reasons: ["matched_taste"], comment });
});

test("opening an anime from Discover keeps its normal detail navigation", async ({ page }) => {
  await page.goto("/discover");
  await page.getByRole("link", { name: /Spirited Away/ }).first().click();
  await expect(page.getByRole("heading", { level: 1, name: "Spirited Away" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Back to chat" })).toHaveCount(0);
  await page.goBack();
  await expect(page).toHaveURL(/\/discover$/);
});
