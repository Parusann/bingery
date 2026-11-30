import { expect, test } from "@playwright/test";

test("a guest rates a Guide reply, saves details, and revises it after another turn", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/chat");
  const composer = page.getByRole("textbox", { name: "Message the guide" });
  const send = page.getByRole("button", { name: "Send", exact: true });
  const ratings = page.getByRole("group", { name: "Rate this reply" });
  const details = page.getByRole("form", { name: "Feedback on this reply" });
  const feedbackResponse = () => page.waitForResponse((response) =>
    response.url().endsWith("/api/chat/feedback") && response.request().method() === "PUT"
  );

  await expect(ratings).toHaveCount(0);
  await composer.fill("Suggest a hand-drawn fantasy movie.");
  await send.click();

  let saved = feedbackResponse();
  await ratings.first().getByRole("button", { name: "Like this reply", exact: true }).click();
  expect(await (await saved).json()).toEqual({ rating: "like", reasons: [], comment: "" });
  await details.getByText("Matched my taste", { exact: true }).click();
  await details.getByText("Clear explanation", { exact: true }).click();
  await details.getByRole("textbox").fill("The mood was exactly right.");
  saved = feedbackResponse();
  await details.getByRole("button", { name: "Save feedback" }).click();
  expect(await (await saved).json()).toEqual({
    rating: "like",
    reasons: ["matched_taste", "clear_explanation"],
    comment: "The mood was exactly right.",
  });
  await expect(details).toHaveCount(0);

  await composer.fill("What else would I like?");
  await send.click();
  await expect(ratings).toHaveCount(2);
  await page.getByRole("button", { name: "Edit feedback" }).click();
  await expect(details.getByLabel("Matched my taste")).toBeChecked();
  await expect(details.getByRole("textbox")).toHaveValue("The mood was exactly right.");

  saved = feedbackResponse();
  await ratings.first().getByRole("button", { name: "Dislike this reply" }).click();
  expect(await (await saved).json()).toEqual({ rating: "dislike", reasons: [], comment: "" });
  await expect(details.getByLabel("Matched my taste")).toHaveCount(0);
  await details.getByText("Included spoilers", { exact: true }).click();
  saved = feedbackResponse();
  await details.getByRole("button", { name: "Save feedback" }).click();
  expect(await (await saved).json()).toEqual({ rating: "dislike", reasons: ["spoilers"], comment: "" });
  await expect(ratings.first().getByRole("button", { name: "Dislike this reply" })).toHaveAttribute("aria-pressed", "true");
  await expect(ratings.last().getByRole("button", { pressed: true })).toHaveCount(0);
});

test("a guest removes bare and detailed feedback independently and can rate the reply again", async ({ page }) => {
  await page.goto("/chat");
  const composer = page.getByRole("textbox", { name: "Message the guide" });
  const send = page.getByRole("button", { name: "Send", exact: true });
  const ratings = page.getByRole("group", { name: "Rate this reply" });
  const editor = page.getByRole("form", { name: "Feedback on this reply" });
  const remove = page.getByRole("button", { name: "Remove feedback", exact: true });
  const waitForRemoval = () => page.waitForResponse((response) =>
    response.url().endsWith("/api/chat/feedback") && response.request().method() === "DELETE"
  );

  await composer.fill("Suggest an anime movie.");
  await send.click();
  await ratings.first().getByRole("button", { name: "Dislike this reply", exact: true }).click();
  await editor.getByText("Included spoilers", { exact: true }).click();
  await editor.getByRole("textbox").fill("Keep the ending a surprise.");
  await editor.getByRole("button", { name: "Save feedback" }).click();
  await expect(editor).toHaveCount(0);

  await composer.fill("Give me a different pick.");
  await send.click();
  await expect(ratings).toHaveCount(2);
  await ratings.last().getByRole("button", { name: "Like this reply", exact: true }).click();
  await expect(remove).toHaveCount(2);
  let deleted = waitForRemoval();
  await remove.last().click();
  expect((await deleted).status()).toBe(204);
  await expect(ratings.last().getByRole("button", { pressed: true })).toHaveCount(0);
  await expect(ratings.first().getByRole("button", { name: "Dislike this reply" })).toHaveAttribute("aria-pressed", "true");
  await expect(editor).toHaveCount(0);

  await page.getByRole("button", { name: "Edit feedback" }).click();
  await expect(editor.getByLabel("Included spoilers")).toBeChecked();
  await expect(editor.getByRole("textbox")).toHaveValue("Keep the ending a surprise.");
  await editor.getByRole("button", { name: "Done", exact: true }).click();
  await expect(editor).toHaveCount(0);
  deleted = waitForRemoval();
  await remove.click();
  expect((await deleted).status()).toBe(204);
  await expect(editor).toHaveCount(0);
  await expect(ratings.getByRole("button", { pressed: true })).toHaveCount(0);
  await expect(remove).toHaveCount(0);

  await ratings.first().getByRole("button", { name: "Dislike this reply", exact: true }).click();
  await expect(page.getByText("Rating saved", { exact: true })).toBeVisible();
  await expect(editor.getByLabel("Included spoilers")).not.toBeChecked();
  await expect(editor.getByRole("textbox")).toHaveValue("");
  await expect(ratings.last().getByRole("button", { pressed: true })).toHaveCount(0);
});
