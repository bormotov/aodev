# Proposal

## Why

Agents sometimes need a decision or missing information before they can continue. A structured request gives a harness enough information to present the questions clearly and return the user's answers in a form the agent can use.

## What Changes

- Add an `ask_user` tool that accepts one or more questions with short option labels, optional descriptions, and a single- or multiple-choice mode. The harness adds a free-text answer path for every question.
- Persist the request and suspend the turn in a waiting-for-user state. Keep the session reserved through long waits and process restarts, and continue the same turn when the harness submits valid answers.
- Retain the questions and accepted answers in session history using the tool call and its linked result.
- Require an explicitly interactive turn with an input adapter and a resumable execution path. Omit the tool when the turn cannot receive a human answer, including subagent, background, and memory-save execution.
- Treat agent-supplied question and option text as untrusted display data.

## Capabilities

### New Capabilities

- `agent-user-input` covers structured questions and answers, eligibility, and the interaction lifecycle.

### Modified Capabilities

- `agent-loop` recognizes a suspended turn as active and distinguishes it from an interrupted running turn.
- `session-storage` persists the pending request and continuation, reserves the session, and recovers resumable waits separately from interrupted turns.
- `http-api-server` preserves durable waits across the server runtime's startup and shutdown lifecycle.

## Impact

This change affects the Python agent loop, the session and turn stores, and the harness runtime. An internal input adapter supplies the seam for future clients. The initially supported execution path is client-mode tool calling with a durable harness.

Out of scope are public API and UI changes, approval flows that grant authority, a Skill about when to ask, and integration with live native-provider callbacks.
