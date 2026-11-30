import { useEffect, useId, useRef, useState } from "react";
import { Check, Plus, ThumbsDown, ThumbsUp } from "lucide-react";
import { Button } from "@/design/Button";
import { cn } from "@/lib/cn";
import type { ChatFeedback } from "@/types/models";

type Rating = ChatFeedback["rating"];

const reasons = {
  like: {
    matched_taste: "Matched my taste",
    good_recommendations: "Good recommendations",
    clear_explanation: "Clear explanation",
    accurate_details: "Accurate details",
  },
  dislike: {
    missed_taste: "Missed my taste",
    irrelevant_recommendations: "Unrelated picks",
    unclear_explanation: "Hard to follow",
    inaccurate_details: "Incorrect details",
    spoilers: "Included spoilers",
  },
};

interface Props {
  feedback?: ChatFeedback | null;
  onSave: (value: ChatFeedback) => Promise<unknown>;
  onRemove: () => Promise<void>;
}

export function ResponseFeedback({ feedback, onSave, onRemove }: Props) {
  const [draft, setDraft] = useState<ChatFeedback | null>(null);
  const [saving, setSaving] = useState<"vote" | "details" | "remove" | null>(null);
  const [notice, setNotice] = useState<"saveFailed" | "removeFailed" | "removed" | null>(null);
  const id = useId();
  const panel = useRef<HTMLFormElement>(null);
  const likeButton = useRef<HTMLButtonElement>(null);
  const opener = useRef<HTMLButtonElement | null>(null);
  const open = draft !== null;
  const saveFailed = notice === "saveFailed";
  const lockDetails = saving === "details" || saving === "remove";

  useEffect(() => {
    if (open) panel.current?.scrollIntoView?.({ block: "nearest" });
    else opener.current?.focus({ preventScroll: true });
  }, [open]);

  async function save(value: ChatFeedback, kind: "vote" | "details") {
    setSaving(kind);
    setNotice(null);
    try {
      await onSave(value);
      if (kind === "details") setDraft(null);
    } catch {
      setNotice("saveFailed");
    } finally {
      setSaving(null);
    }
  }

  async function remove() {
    if (saving || !feedback) return;
    setSaving("remove");
    setNotice(null);
    try {
      await onRemove();
      opener.current = likeButton.current;
      likeButton.current?.focus({ preventScroll: true });
      setDraft(null);
      setNotice("removed");
    } catch {
      setNotice("removeFailed");
    } finally {
      setSaving(null);
    }
  }

  function choose(rating: Rating, trigger: HTMLButtonElement) {
    if (saving || draft?.rating === rating) return;
    opener.current = trigger;
    setNotice(null);
    if (feedback?.rating === rating) {
      setDraft(feedback);
    } else {
      const vote = { rating, reasons: [], comment: "" };
      setDraft(vote);
      void save(vote, "vote");
    }
  }

  function close() {
    setDraft(null);
    setNotice(null);
  }

  const selectedRating = draft?.rating ?? feedback?.rating;
  const dirty = draft && (
    draft.rating !== feedback?.rating ||
    draft.comment.trim() !== feedback.comment ||
    draft.reasons.length !== feedback.reasons.length ||
    draft.reasons.some((reason) => !feedback.reasons.includes(reason))
  );
  let status = "Rate this reply";
  if (saving === "remove") status = "Removing feedback…";
  else if (saving === "vote") status = "Saving rating…";
  else if (notice === "removed") status = "Feedback removed";
  else if (draft && draft.rating !== feedback?.rating) status = "Rating unsaved";
  else if (feedback) status = open ? "Rating saved" : "Feedback saved";

  const removeButton = feedback && (
    <button
      type="button"
      disabled={!!saving}
      onClick={remove}
      className="mr-auto rounded-sm py-2 text-xs text-text-muted underline decoration-border-strong underline-offset-4 hover:text-text disabled:opacity-50"
    >
      Remove feedback
    </button>
  );
  const removalError = notice === "removeFailed" && (
    <p role="alert" className="mt-2 text-xs text-danger">Couldn’t remove your feedback. Try again.</p>
  );

  return (
    <div className="w-full min-w-0 max-w-[31rem]">
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
        <div role="group" aria-label="Rate this reply" className="inline-flex rounded-pill border border-border bg-surface p-0.5">
          {(["like", "dislike"] as const).map((rating) => {
            const Icon = rating === "like" ? ThumbsUp : ThumbsDown;
            const label = rating === "like" ? "Like this reply" : "Dislike this reply";
            return (
              <button
                key={rating}
                ref={rating === "like" ? likeButton : undefined}
                type="button"
                title={label}
                aria-label={label}
                aria-pressed={selectedRating === rating}
                aria-expanded={draft?.rating === rating}
                aria-controls={open ? id : undefined}
                aria-disabled={!!saving}
                onClick={(event) => choose(rating, event.currentTarget)}
                className={cn(
                  "inline-grid h-9 w-10 place-items-center rounded-pill border border-transparent text-text-muted transition-colors",
                  "hover:bg-surface-strong hover:text-text focus-visible:z-10",
                  "aria-pressed:border-amber/35 aria-pressed:bg-amber/[0.13] aria-pressed:text-amber-hi"
                )}
              >
                <Icon aria-hidden="true" size={16} strokeWidth={1.7} />
              </button>
            );
          })}
        </div>
        <span role="status" className="inline-flex items-center gap-1.5 text-xs text-text-muted">
          {feedback && !saving && (!draft || draft.rating === feedback.rating) && (
            <Check size={14} aria-hidden="true" className="text-sage" />
          )}
          {status}
        </span>
        {feedback && (
          <button
            type="button"
            hidden={open}
            disabled={!!saving}
            aria-label="Edit feedback"
            onClick={(event) => choose(feedback.rating, event.currentTarget)}
            className="rounded-sm py-1 text-xs text-amber underline decoration-amber/40 underline-offset-4 hover:text-amber-hi"
          >
            Edit
          </button>
        )}
        {!open && removeButton}
      </div>
      {!open && removalError}

      {draft && (
        <form
          ref={panel}
          id={id}
          aria-label="Feedback on this reply"
          onSubmit={(event) => {
            event.preventDefault();
            if (saving) return;
            if (dirty || saveFailed) void save({ ...draft, comment: draft.comment.trim() }, "details");
            else close();
          }}
          className="mt-2.5 scroll-my-3 rounded-lg border border-amber/20 bg-gradient-to-br from-amber/[0.065] to-surface p-4 shadow-e1 sm:p-5"
        >
          <fieldset disabled={lockDetails} className="min-w-0">
            <legend className="font-display text-heading text-text">
              {draft.rating === "like" ? "What worked for you?" : "What could be better?"}
            </legend>
            <p className="mt-1 text-xs text-text-muted">Choose any reasons that apply.</p>
            <div className="mt-3 flex flex-wrap gap-2">
              {Object.entries(reasons[draft.rating]).map(([code, label]) => {
                const checked = draft.reasons.includes(code);
                const Icon = checked ? Check : Plus;
                return (
                  <label key={code} className="relative cursor-pointer">
                    <input
                      type="checkbox"
                      className="peer sr-only"
                      checked={checked}
                      onChange={() => setDraft({
                        ...draft,
                        reasons: checked ? draft.reasons.filter((r) => r !== code) : [...draft.reasons, code],
                      })}
                    />
                    <span className={cn(
                      "inline-flex min-h-8 items-center gap-1.5 rounded-pill border border-border-strong bg-bg/30 px-3 py-1 text-xs text-text-muted transition-colors",
                      "hover:border-amber/40 hover:text-text peer-focus-visible:outline peer-focus-visible:outline-2 peer-focus-visible:outline-offset-2 peer-focus-visible:outline-amber",
                      "peer-checked:border-amber/55 peer-checked:bg-amber/[0.12] peer-checked:text-amber-hi"
                    )}>
                      <Icon size={13} aria-hidden="true" />
                      {label}
                    </span>
                  </label>
                );
              })}
            </div>
          </fieldset>
          <label htmlFor={id + "-comment"} className="mt-4 block text-caption font-medium">
            Add a comment <span className="font-normal text-text-muted">(optional)</span>
          </label>
          <textarea
            id={id + "-comment"}
            value={draft.comment}
            onChange={(event) => setDraft({ ...draft, comment: event.target.value })}
            maxLength={2000}
            disabled={lockDetails}
            rows={2}
            placeholder={draft.rating === "like" ? "What stood out to you?" : "What would you change?"}
            className="mt-1.5 block w-full resize-y rounded-md border border-border-strong bg-bg/40 px-3 py-2 text-sm text-text placeholder:text-text-dim focus:border-amber/60 focus:outline-none focus:ring-1 focus:ring-amber/45"
          />
          {saveFailed && <p role="alert" className="mt-2 text-xs text-danger">Couldn’t save your feedback. Try again when you’re ready.</p>}
          {removalError}
          <div className="mt-3 flex flex-wrap items-center justify-end gap-3">
            {removeButton}
            {(dirty || saveFailed) && !saving && (
              <button type="button" onClick={close} className="rounded-sm py-2 text-xs text-text-muted hover:text-text">
                Cancel
              </button>
            )}
            <Button type="submit" variant={dirty || saveFailed ? "primary" : "ghost"} size="sm" loading={saving === "details"} disabled={!!saving}>
              {saving === "details" ? "Saving…" : saveFailed ? "Try again" : dirty ? "Save feedback" : "Done"}
            </Button>
          </div>
        </form>
      )}
    </div>
  );
}
