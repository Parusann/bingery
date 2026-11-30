import { useState } from "react";
import { act, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import type { ChatFeedback } from "@/types/models";
import { ResponseFeedback } from "./ResponseFeedback";

function renderFeedback(save: (value: ChatFeedback) => Promise<void>, initial?: ChatFeedback, remove = async () => {}) {
  function Reply() {
    const [feedback, setFeedback] = useState(initial);
    return <ResponseFeedback feedback={feedback} onSave={async (value) => {
      await save(value);
      setFeedback(value);
    }} onRemove={async () => {
      await remove();
      setFeedback(undefined);
    }} />;
  }
  render(<Reply />);
  return userEvent.setup();
}

describe("ResponseFeedback", () => {
  it("keeps a bare vote and its draft on removal failure and clears both after retry", async () => {
    const remove = vi.fn().mockRejectedValueOnce(new Error("offline")).mockResolvedValue(undefined);
    const user = renderFeedback(vi.fn(), { rating: "like", reasons: [], comment: "" }, remove);
    const like = screen.getByRole("button", { name: "Like this reply" });
    await user.click(like);
    await user.type(screen.getByRole("textbox"), "Unsent comment");
    await user.click(screen.getByRole("button", { name: "Remove feedback" }));
    expect(screen.getByRole("alert")).toHaveTextContent("Couldn’t remove");
    expect(like).toHaveAttribute("aria-pressed", "true");
    expect(screen.getByRole("textbox")).toHaveValue("Unsent comment");
    await user.click(screen.getByRole("button", { name: "Remove feedback" }));
    expect(screen.getByText("Feedback removed")).toBeVisible();
    expect(like).toHaveAttribute("aria-pressed", "false");
    expect(like).toHaveFocus();
    expect(screen.queryByRole("textbox")).toBeNull();
    expect(remove).toHaveBeenCalledTimes(2);
  });

  it("records a one-click vote and keeps edits made while it is saving", async () => {
    let finishVote!: () => void;
    const save = vi.fn().mockResolvedValue(undefined).mockImplementationOnce(
      () => new Promise<void>((resolve) => { finishVote = resolve; }),
    );
    const user = renderFeedback(save);
    const like = screen.getByRole("button", { name: "Like this reply" });
    await user.click(like);
    expect(save).toHaveBeenCalledWith({ rating: "like", reasons: [], comment: "" });
    await user.click(screen.getByRole("button", { name: "Dislike this reply" }));
    await user.click(screen.getByLabelText("Matched my taste"));
    await user.click(screen.getByLabelText("Clear explanation"));
    await user.type(screen.getByRole("textbox"), " Fits my list. ");
    expect(save).toHaveBeenCalledTimes(1);
    await act(async () => { finishVote(); });

    await user.click(screen.getByRole("button", { name: "Save feedback" }));
    expect(save).toHaveBeenLastCalledWith({
      rating: "like", reasons: ["matched_taste", "clear_explanation"], comment: "Fits my list.",
    });
    expect(screen.getByText("Feedback saved")).toBeVisible();
    expect(like).toHaveFocus();
    await user.click(screen.getByRole("button", { name: "Edit feedback" }));
    expect(screen.getByLabelText("Matched my taste")).toBeChecked();
    expect(screen.getByRole("textbox")).toHaveValue("Fits my list.");
    await user.click(screen.getByRole("button", { name: "Done" }));
    expect(screen.getByRole("button", { name: "Edit feedback" })).toHaveFocus();
    expect(save).toHaveBeenCalledTimes(2);
  });

  it("retries a failed rating switch with the new reasons and keeps the previous saved feedback until success", async () => {
    const save = vi.fn().mockRejectedValueOnce(new Error("offline")).mockResolvedValue(undefined);
    const user = renderFeedback(save, { rating: "like", reasons: ["matched_taste"], comment: "Great picks" });
    await user.click(screen.getByRole("button", { name: "Dislike this reply" }));
    expect(save).toHaveBeenCalledWith({ rating: "dislike", reasons: [], comment: "" });
    expect(screen.getByText("Rating unsaved")).toBeVisible();
    expect(screen.getByRole("alert")).toBeVisible();
    expect(screen.queryByLabelText("Matched my taste")).toBeNull();
    await user.click(screen.getByRole("checkbox", { name: "Incorrect details" }));
    await user.type(screen.getByRole("textbox"), "Wrong year");
    await user.click(screen.getByRole("button", { name: "Try again" }));
    expect(save).toHaveBeenLastCalledWith({
      rating: "dislike", reasons: ["inaccurate_details"], comment: "Wrong year",
    });
    expect(screen.getByRole("button", { name: "Dislike this reply" })).toHaveAttribute("aria-pressed", "true");
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("preserves unsent edits after failure and restores saved details if canceled", async () => {
    const save = vi.fn().mockRejectedValue(new Error("offline"));
    const user = renderFeedback(save, { rating: "dislike", reasons: ["spoilers"], comment: "Too much plot." });
    await user.click(screen.getByRole("button", { name: "Edit feedback" }));
    await user.click(screen.getByLabelText("Hard to follow"));
    await user.clear(screen.getByRole("textbox"));
    await user.type(screen.getByRole("textbox"), "Please avoid revealing the ending.");
    await user.click(screen.getByRole("button", { name: "Save feedback" }));
    expect(screen.getByRole("alert")).toBeVisible();
    expect(screen.getByLabelText("Hard to follow")).toBeChecked();
    expect(screen.getByRole("textbox")).toHaveValue("Please avoid revealing the ending.");

    await user.click(screen.getByRole("button", { name: "Cancel" }));
    await user.click(screen.getByRole("button", { name: "Edit feedback" }));
    expect(screen.getByLabelText("Hard to follow")).not.toBeChecked();
    expect(screen.getByLabelText("Included spoilers")).toBeChecked();
    expect(screen.getByRole("textbox")).toHaveValue("Too much plot.");
    expect(save).toHaveBeenCalledTimes(1);
  });
});
