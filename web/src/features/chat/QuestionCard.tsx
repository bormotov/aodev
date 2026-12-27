import { type FormEvent, useId, useRef, useState } from "react";
import { FormActions } from "../../components/actions";
import { Button } from "../../components/ui";
import { text as ui } from "../../strings";
import { ChatSubmissionActions } from "./ChatActions";
import {
  type AnswerInput,
  type AskUserQuestion,
  buildSubmission,
  emptyDraft,
  type QuestionDraft,
  type QuestionOutcome,
  type UserInputRequest,
} from "./userInput";

function sourceLine(sourceLabel?: string): string {
  return sourceLabel ? ui.questionFrom(sourceLabel) : ui.questionFromAgent;
}

function outcomeLabel(outcome: QuestionOutcome): string {
  switch (outcome.kind) {
    case "answered":
      return ui.questionOutcomeAnswered;
    case "dismissed":
      return ui.questionOutcomeDismissed;
    case "cancelled":
      return ui.questionOutcomeCancelled;
    default:
      return ui.questionOutcomeUnanswered;
  }
}

/**
 * One inline card of structured questions a user can answer or dismiss.
 *
 * Every question shows its choice controls and a visible free-text field.
 * An explicit per-question toggle selects the free-text answer mode, so the
 * option controls and the field never compete for the same answer. All
 * authored text renders in plain text nodes, and duplicate actions are
 * blocked while a submission is in flight.
 */
export function QuestionFormCard({
  request,
  drafts,
  onDraftChange,
  onSubmit,
  onDismiss,
  busy = false,
  error = "",
  sourceLabel,
  onSubmitBranch,
}: {
  request: UserInputRequest;
  drafts: Record<string, QuestionDraft>;
  onDraftChange: (questionId: string, draft: QuestionDraft) => void;
  onSubmit: (answers: AnswerInput[]) => void | Promise<void>;
  onSubmitBranch?: (answers: AnswerInput[]) => void | Promise<void>;
  onDismiss: () => void | Promise<void>;
  busy?: boolean;
  error?: string;
  sourceLabel?: string;
}) {
  const [localError, setLocalError] = useState("");
  const submitting = useRef(false);
  const uid = useId();
  const source = sourceLine(sourceLabel);
  const message = localError || error;
  async function act(action: () => void | Promise<void>) {
    if (busy || submitting.current) return;
    submitting.current = true;
    setLocalError("");
    try {
      await action();
    } finally {
      submitting.current = false;
    }
  }
  function submit(send: typeof onSubmit) {
    void act(() => {
      const submission = buildSubmission(request, drafts);
      if (!submission.ok) {
        setLocalError(ui.questionIncomplete);
        return;
      }
      return send(submission.answers);
    });
  }
  return (
    <form
      className="question-card question-card-live"
      aria-label={source}
      onSubmit={(event: FormEvent) => {
        event.preventDefault();
        submit(onSubmit);
      }}
    >
      <p className="question-card-source">{source}</p>
      {request.questions.map((question) => {
        const draft = drafts[question.id] ?? emptyDraft();
        const groupName = `${uid}${question.id}`;
        return (
          <fieldset className="question" key={question.id} disabled={busy}>
            <legend>{question.text}</legend>
            <div className="question-options">
              {question.options.map((option) => (
                <label className="question-option" key={option.id}>
                  <input
                    type={question.mode === "single" ? "radio" : "checkbox"}
                    name={groupName}
                    checked={draft.optionIds.includes(option.id)}
                    disabled={draft.freeText}
                    onChange={() =>
                      onDraftChange(question.id, {
                        ...draft,
                        optionIds:
                          question.mode === "single"
                            ? [option.id]
                            : draft.optionIds.includes(option.id)
                              ? draft.optionIds.filter((id) => id !== option.id)
                              : [...draft.optionIds, option.id],
                      })
                    }
                  />
                  <span className="question-option-label">{option.label}</span>
                  {option.description && (
                    <span className="question-option-description">
                      {option.description}
                    </span>
                  )}
                </label>
              ))}
            </div>
            <label className="question-free-text-toggle">
              <input
                type="checkbox"
                checked={draft.freeText}
                onChange={(event) =>
                  onDraftChange(question.id, {
                    ...draft,
                    freeText: event.target.checked,
                  })
                }
              />
              {ui.questionUseFreeText}
            </label>
            <label className="question-text-field">
              {ui.questionYourAnswer}
              <input
                type="text"
                value={draft.text}
                disabled={!draft.freeText}
                onChange={(event) =>
                  onDraftChange(question.id, {
                    ...draft,
                    text: event.target.value,
                  })
                }
              />
            </label>
          </fieldset>
        );
      })}
      {message && (
        <p className="question-error" role="alert">
          {message}
        </p>
      )}
      <FormActions
        optOut={
          <Button onClick={() => void act(onDismiss)} disabled={busy}>
            {ui.dismissQuestion}
          </Button>
        }
      >
        <ChatSubmissionActions
          label={ui.submitAnswers}
          type="submit"
          disabled={busy}
          busy={busy}
          branch={
            onSubmitBranch && {
              label: ui.submitAnswersInNewBranch,
              onSubmit: () => submit(onSubmitBranch),
            }
          }
        />
      </FormActions>
    </form>
  );
}

/**
 * Read-only view of one resolved (or closed) set of questions.
 *
 * It keeps the original questions with their accepted answers, or names the
 * recorded outcome when the request was dismissed, cancelled or closed
 * without an answer. It has no answer controls.
 */
export function QuestionHistoryCard({
  questions,
  outcome,
  sourceLabel,
}: {
  questions: AskUserQuestion[];
  outcome: QuestionOutcome;
  sourceLabel?: string;
}) {
  return (
    <section
      className="question-card question-card-history"
      aria-label={sourceLine(sourceLabel)}
    >
      <p className="question-card-source">{sourceLine(sourceLabel)}</p>
      <p className="question-card-outcome">{outcomeLabel(outcome)}</p>
      <ol className="question-list">
        {questions.map((question, index) => {
          const entry =
            outcome.kind === "answered" ? outcome.entries[index] : undefined;
          return (
            // biome-ignore lint/suspicious/noArrayIndexKey: persisted questions carry no wire-visible stable id; their order and text are the identity.
            <li className="question" key={`${index}-${question.text}`}>
              <p className="question-text">{question.text}</p>
              {entry ? (
                "selected" in entry ? (
                  <ul className="question-answer-options">
                    {entry.selected.map((label, labelIndex) => (
                      // biome-ignore lint/suspicious/noArrayIndexKey: accepted labels are literal display data without stable ids.
                      <li key={`${labelIndex}-${label}`}>{label}</li>
                    ))}
                  </ul>
                ) : (
                  <p className="question-answer-text">{entry.answer}</p>
                )
              ) : outcome.kind === "answered" ? (
                <p className="question-answer-empty">
                  {ui.questionOutcomeUnanswered}
                </p>
              ) : null}
            </li>
          );
        })}
      </ol>
    </section>
  );
}
