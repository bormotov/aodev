import type { components } from "../../api/schema";

export type UserInputRequest = components["schemas"]["UserInputRequest"];
export type UserInputQuestion = components["schemas"]["UserInputQuestion"];

/** Tool name the harness uses for structured questions in the transcript. */
export const ASK_USER_TOOL_NAME = "ask_user";

/** Result text the harness records when a wait is cancelled. */
export const CANCELLED_RESULT_TEXT =
  "[tool error] Cancelled while waiting for user input.";

/**
 * Question shape recovered from persisted `ask_user` call arguments.
 *
 * Call arguments are authored by the model and carry labels rather than the
 * harness-allocated option identifiers, so history cards are built from this
 * shape while live forms use the identifier-bearing `UserInputQuestion`.
 */
export interface AskUserOption {
  label: string;
  description?: string;
}

export interface AskUserQuestion {
  text: string;
  mode: "single" | "multiple";
  options: AskUserOption[];
}

/** One accepted answer entry from a resolved `ask_user` tool result. */
export type AnswerEntry =
  | { question_id: string; question: string; selected: string[] }
  | { question_id: string; question: string; answer: string };

export type QuestionOutcome =
  | { kind: "answered"; entries: AnswerEntry[] }
  | { kind: "dismissed" }
  | { kind: "cancelled" }
  | { kind: "unanswered" };

/** Editable state of one question in a live form. */
export type QuestionDraft = {
  freeText: boolean;
  optionIds: string[];
  text: string;
};

export function emptyDraft(): QuestionDraft {
  return { freeText: false, optionIds: [], text: "" };
}

/** One answer entry of a submission, matching the API's `UserInputAnswer`. */
export interface AnswerInput {
  question_id: string;
  option_ids?: string[];
  text?: string;
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function isNonblankString(value: unknown): value is string {
  return typeof value === "string" && value.trim().length > 0;
}

function isChoiceMode(value: unknown): value is "single" | "multiple" {
  return value === "single" || value === "multiple";
}

/**
 * Validate `ask_user` call arguments and recover their questions.
 *
 * Only structural validation runs: question text, option labels and
 * descriptions are untrusted display data and are kept verbatim. Anything that
 * does not match the expected shape returns `null` so callers keep the
 * generic transcript rendering.
 */
export function parseAskUserArguments(args: unknown): AskUserQuestion[] | null {
  if (!isRecord(args)) return null;
  const questions = args.questions;
  if (!Array.isArray(questions) || questions.length === 0) return null;
  const parsed: AskUserQuestion[] = [];
  for (const rawQuestion of questions) {
    if (!isRecord(rawQuestion)) return null;
    const text = rawQuestion.text;
    const mode = rawQuestion.mode;
    const rawOptions = rawQuestion.options;
    if (!isNonblankString(text)) return null;
    if (!isChoiceMode(mode)) return null;
    if (!Array.isArray(rawOptions) || rawOptions.length === 0) return null;
    const options: AskUserOption[] = [];
    for (const rawOption of rawOptions) {
      if (!isRecord(rawOption)) return null;
      const label = rawOption.label;
      const description = rawOption.description;
      if (!isNonblankString(label)) return null;
      if (description !== undefined && typeof description !== "string")
        return null;
      options.push(
        description === undefined ? { label } : { label, description },
      );
    }
    parsed.push({ text, mode, options });
  }
  return parsed;
}

function parseAnswerEntries(value: unknown): AnswerEntry[] | null {
  if (!Array.isArray(value) || value.length === 0) return null;
  const entries: AnswerEntry[] = [];
  for (const item of value) {
    if (!isRecord(item)) return null;
    const { question_id, question, selected, answer } = item;
    if (!isNonblankString(question_id) || !isNonblankString(question))
      return null;
    const hasSelected = selected !== undefined;
    const hasAnswer = answer !== undefined;
    if (hasSelected === hasAnswer) return null;
    if (hasSelected) {
      if (
        !Array.isArray(selected) ||
        selected.length === 0 ||
        selected.some((label) => !isNonblankString(label))
      )
        return null;
      entries.push({
        question_id,
        question,
        selected: selected as string[],
      });
    } else {
      if (!isNonblankString(answer)) return null;
      entries.push({ question_id, question, answer });
    }
  }
  return entries;
}

/**
 * Recognize the outcome recorded by a linked `ask_user` tool result.
 *
 * Returns `null` when the text is not one of the recognized outcomes (an
 * unrelated tool result, malformed JSON or answer entries with the wrong
 * shape), so callers fall back to generic rendering.
 */
export function parseAskUserResult(text: string): QuestionOutcome | null {
  if (text === CANCELLED_RESULT_TEXT) return { kind: "cancelled" };
  let parsed: unknown;
  try {
    parsed = JSON.parse(text);
  } catch {
    return null;
  }
  if (isRecord(parsed)) {
    const keys = Object.keys(parsed);
    if (keys.length === 1 && keys[0] === "declined" && parsed.declined === true)
      return { kind: "dismissed" };
    return null;
  }
  const entries = parseAnswerEntries(parsed);
  return entries === null ? null : { kind: "answered", entries };
}

export type Submission =
  | { ok: true; answers: AnswerInput[] }
  | { ok: false; reason: "incomplete" };

/**
 * Build one answer per question from the current drafts.
 *
 * Each entry carries exactly one answer type: distinct valid option
 * identifiers in choice mode, or nonblank free text in free-text mode. A
 * question without a usable draft makes the whole submission incomplete, so
 * the form can report it before any request is sent.
 */
export function buildSubmission(
  request: UserInputRequest,
  drafts: Record<string, QuestionDraft>,
): Submission {
  const answers: AnswerInput[] = [];
  for (const question of request.questions) {
    const draft = drafts[question.id] ?? emptyDraft();
    if (draft.freeText) {
      if (!draft.text.trim()) return { ok: false, reason: "incomplete" };
      answers.push({ question_id: question.id, text: draft.text });
      continue;
    }
    const optionIds = draft.optionIds.filter((id) =>
      question.options.some((option) => option.id === id),
    );
    if (optionIds.length === 0) return { ok: false, reason: "incomplete" };
    if (question.mode === "single" && optionIds.length !== 1)
      return { ok: false, reason: "incomplete" };
    answers.push({
      question_id: question.id,
      option_ids: [...new Set(optionIds)],
    });
  }
  if (answers.length !== request.questions.length)
    return { ok: false, reason: "incomplete" };
  return { ok: true, answers };
}
