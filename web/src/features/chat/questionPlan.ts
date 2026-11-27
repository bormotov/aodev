import type { components } from "../../api/schema";
import {
  ASK_USER_TOOL_NAME,
  type AskUserQuestion,
  parseAskUserArguments,
  parseAskUserResult,
  type QuestionOutcome,
} from "./userInput";

type Message = components["schemas"]["Message"];

/** A resolved set of questions rendered as read-only history at its call. */
export interface ResolvedQuestionCall {
  questions: AskUserQuestion[];
  outcome: QuestionOutcome;
}

export interface RecognizedCall {
  callId: string;
  questions: AskUserQuestion[];
}

export interface MessageQuestions {
  /** Recognized resolved calls, keyed by tool call id. */
  cards: Map<string, ResolvedQuestionCall>;
  /** Recognized calls still missing their linked result, in call order. */
  boundaries: RecognizedCall[];
  /** True when this tool message is consumed by a card in another message. */
  hideResult: boolean;
}

export interface QuestionBoundary {
  messageId: string;
  callId: string;
}

export interface QuestionPlan {
  byMessage: Map<string, MessageQuestions>;
  /** Unresolved recognized calls in transcript order. */
  boundaries: QuestionBoundary[];
  /** Recognized `ask_user` call ids already present in the transcript. */
  knownCallIds: Set<string>;
  /** Tool message ids whose result renders inside a card. */
  hiddenResultIds: Set<string>;
}

export function emptyQuestionPlan(): QuestionPlan {
  return {
    byMessage: new Map(),
    boundaries: [],
    knownCallIds: new Set(),
    hiddenResultIds: new Set(),
  };
}

function messageText(message: Message): string {
  return message.content
    .filter((part) => part.type === "text" && typeof part.text === "string")
    .map((part) => part.text as string)
    .join("");
}

/**
 * Classify `ask_user` calls and their linked results across the transcript.
 *
 * A call is recognized only when its arguments parse as structured questions.
 * A recognized call with a matching answer, dismissal or cancellation result
 * becomes a read-only card and consumes its tool message; a recognized call
 * without a result becomes a boundary where a pending form can appear.
 * Unrelated calls, malformed arguments and unrecognized result shapes keep
 * the generic transcript rendering.
 */
export function buildQuestionPlan(messages: Message[]): QuestionPlan {
  const byId = new Map(messages.map((message) => [message.id, message]));
  const position = new Map<string, number>();
  const resultsById = new Map<string, string[]>();
  messages.forEach((message, index) => {
    position.set(message.id, index);
    if (message.role === "tool" && message.tool_call_id) {
      const existing = resultsById.get(message.tool_call_id);
      if (existing) existing.push(message.id);
      else resultsById.set(message.tool_call_id, [message.id]);
    }
  });
  // A call id may repeat across turns, so each call consumes the next result
  // that follows it instead of pairing every call with the same tool message.
  const taken = new Set<string>();
  const takeResult = (
    callId: string,
    callIndex: number,
  ): Message | undefined => {
    for (const resultId of resultsById.get(callId) ?? []) {
      if (taken.has(resultId)) continue;
      const resultIndex = position.get(resultId) ?? -1;
      const resultMessage = byId.get(resultId);
      if (resultIndex > callIndex && resultMessage) {
        taken.add(resultId);
        return resultMessage;
      }
    }
    return undefined;
  };
  const plan = emptyQuestionPlan();
  const entry = (id: string): MessageQuestions => {
    let existing = plan.byMessage.get(id);
    if (!existing) {
      existing = { cards: new Map(), boundaries: [], hideResult: false };
      plan.byMessage.set(id, existing);
    }
    return existing;
  };
  messages.forEach((message, callIndex) => {
    if (message.role !== "assistant" || !message.tool_calls) return;
    for (const call of message.tool_calls) {
      if (call.name !== ASK_USER_TOOL_NAME) continue;
      const questions = parseAskUserArguments(call.arguments);
      if (!questions) continue;
      plan.knownCallIds.add(call.id);
      const resultMessage = takeResult(call.id, callIndex);
      if (!resultMessage) {
        entry(message.id).boundaries.push({ callId: call.id, questions });
        plan.boundaries.push({ messageId: message.id, callId: call.id });
        continue;
      }
      const outcome = parseAskUserResult(messageText(resultMessage));
      if (!outcome) continue;
      if (outcome.kind === "answered") {
        // Entries follow the request's question order; the recorded question
        // text must still describe the same question before it is displayed.
        if (outcome.entries.length !== questions.length) continue;
        if (
          outcome.entries.some(
            (answer, index) => answer.question !== questions[index].text,
          )
        )
          continue;
      }
      entry(message.id).cards.set(call.id, { questions, outcome });
      plan.hiddenResultIds.add(resultMessage.id);
    }
  });
  for (const messageId of plan.hiddenResultIds) {
    entry(messageId).hideResult = true;
  }
  return plan;
}
