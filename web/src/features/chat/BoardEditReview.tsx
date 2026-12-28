import { type FormEvent, useRef, useState } from "react";
import { FormActions } from "../../components/actions";
import { Button } from "../../components/ui";
import { text as ui } from "../../strings";
import {
  type BoardEditOutcome,
  type BoardEditPreview,
  type BoardEditReview,
  parseBoardEditPreview,
  type ToolApprovalRequest,
} from "./boardEdits";

function fieldLabel(field: BoardEditPreview["changes"][number]["field"]) {
  return ui.boardEditFields[field];
}

function outcomeLabel(outcome: BoardEditOutcome): string {
  switch (outcome) {
    case "applied":
      return ui.boardEditOutcomeApplied;
    case "denied":
      return ui.boardEditOutcomeDenied;
    case "stale":
      return ui.boardEditOutcomeStale;
    case "cancelled":
      return ui.boardEditOutcomeCancelled;
    case "failed":
      return ui.boardEditOutcomeFailed;
    case "expired":
      return ui.boardEditOutcomeExpired;
  }
}

function diffLineKind(
  line: string,
): "header" | "hunk" | "addition" | "removal" | "context" {
  if (line.startsWith("+++") || line.startsWith("---")) return "header";
  if (line.startsWith("@@")) return "hunk";
  if (line.startsWith("+")) return "addition";
  if (line.startsWith("-")) return "removal";
  return "context";
}

function diffLines(diff: string): { key: string; line: string }[] {
  const body = diff.endsWith("\n") ? diff.slice(0, -1) : diff;
  const occurrences = new Map<string, number>();
  return body.split("\n").map((line) => {
    const count = (occurrences.get(line) ?? 0) + 1;
    occurrences.set(line, count);
    return { key: `${line}\u0000${count}`, line };
  });
}

function BoardEditDetails({ preview }: { preview: BoardEditPreview }) {
  return (
    <div className="board-edit-details">
      <dl className="board-edit-meta">
        <div className="board-edit-meta-item">
          <dt>{ui.boardEditProject}</dt>
          <dd>{preview.project_name}</dd>
        </div>
        <div className="board-edit-meta-item">
          <dt>{ui.boardEditCard}</dt>
          <dd>{preview.card_title}</dd>
        </div>
        <div className="board-edit-meta-item">
          <dt>{ui.boardEditReason}</dt>
          <dd>{preview.reason}</dd>
        </div>
      </dl>
      <div className="board-edit-changes">
        {preview.changes.map((change) => {
          const label = fieldLabel(change.field);
          return (
            <section
              className="board-edit-change"
              key={change.field}
              aria-label={label}
            >
              <h4 className="board-edit-change-field">{label}</h4>
              <fieldset className="board-edit-diff-wrap">
                <legend className="sr-only">{ui.boardEditDiff(label)}</legend>
                <pre className="board-edit-diff">
                  <code>
                    {diffLines(change.diff).map(({ key, line }) => (
                      <span
                        className={`board-edit-diff-line board-edit-diff-${diffLineKind(line)}`}
                        key={key}
                      >
                        {line}
                      </span>
                    ))}
                  </code>
                </pre>
              </fieldset>
            </section>
          );
        })}
      </div>
    </div>
  );
}

/**
 * Pending inline review for one server-prepared board edit.
 *
 * The comparison is literal display data. Applying requires this exact
 * preview ID through the answer handler; there is no reusable choice and no
 * automatic acceptance gesture.
 */
export function BoardEditPendingCard({
  request,
  participantLabel,
  busy = false,
  error = "",
  onDecide,
}: {
  request: ToolApprovalRequest;
  participantLabel: string;
  busy?: boolean;
  error?: string;
  onDecide: (decision: "allow_once" | "deny") => void | Promise<void>;
}) {
  const submitting = useRef(false);
  const [pendingDecision, setPendingDecision] = useState(false);
  const preview = parseBoardEditPreview(request.preview);
  async function decide(decision: "allow_once" | "deny") {
    if (busy || pendingDecision || submitting.current) return;
    if (decision === "allow_once" && !preview) return;
    submitting.current = true;
    setPendingDecision(true);
    try {
      await onDecide(decision);
    } finally {
      submitting.current = false;
      setPendingDecision(false);
    }
  }
  function submit(event: FormEvent) {
    event.preventDefault();
    void decide("allow_once");
  }
  const disabled = busy || pendingDecision;
  if (!preview) {
    return (
      <section
        className="question-card board-edit-card board-edit-card-incomplete"
        aria-label={ui.boardEditReviewLabel}
      >
        <p className="question-card-source">
          {ui.boardEditRequestedBy(participantLabel)}
        </p>
        <output className="board-edit-unavailable">
          {ui.boardEditPreviewUnavailable}
        </output>
        {error && (
          <p className="question-error" role="alert">
            {error}
          </p>
        )}
        <FormActions
          optOut={
            <Button
              type="button"
              onClick={() => void decide("deny")}
              disabled={disabled}
            >
              {ui.rejectBoardEdit}
            </Button>
          }
        />
      </section>
    );
  }
  return (
    <form
      className="question-card board-edit-card board-edit-card-live"
      aria-label={ui.boardEditReviewLabel}
      onSubmit={submit}
    >
      <p className="question-card-source">
        {ui.boardEditRequestedBy(participantLabel)}
      </p>
      <BoardEditDetails preview={preview} />
      {error && (
        <p className="question-error" role="alert">
          {error}
        </p>
      )}
      <FormActions
        optOut={
          <Button
            type="button"
            onClick={() => void decide("deny")}
            disabled={disabled}
          >
            {ui.rejectBoardEdit}
          </Button>
        }
      >
        <Button type="submit" variant="primary" disabled={disabled}>
          {ui.applyBoardEdit}
        </Button>
      </FormActions>
    </form>
  );
}

/** Read-only resolution record preserving the comparison after reload. */
export function BoardEditHistoryCard({
  review,
  participantLabel,
}: {
  review: BoardEditReview;
  participantLabel: string;
}) {
  const preview = parseBoardEditPreview(review.preview);
  return (
    <section
      className="question-card board-edit-card board-edit-card-history"
      aria-label={ui.boardEditReviewLabel}
    >
      <p className="question-card-source">
        {ui.boardEditRequestedBy(participantLabel)}
      </p>
      <p className="question-card-outcome">{outcomeLabel(review.outcome)}</p>
      {review.outcome === "stale" && (
        <p className="board-edit-stale">{ui.boardEditStale}</p>
      )}
      {preview ? (
        <BoardEditDetails preview={preview} />
      ) : (
        <p className="board-edit-unavailable">
          {ui.boardEditPreviewUnavailable}
        </p>
      )}
    </section>
  );
}
