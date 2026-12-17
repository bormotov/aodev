# Design

## Context

The two execution modes disagree about tool failures:

- Client mode (`aodev_core/loop.py`, the batch dispatch): a lookup or invocation exception becomes
  an executor-authored `[tool error]` reply, then the loop appends skipped replies for the rest of
  the batch and returns `TurnFailed` reason `tool_error`.
- Native mode: `NativeToolExecutor.execute` converts the same exceptions with
  `tool_failure_result` and releases the SDK callback, so generation continues and the model can
  react.

Several specs currently assert the client behavior: `agent-loop` ("Turn failures are reported as
events", "Failed client tool calls have recorded replies", "Terminal agent-loop failures name their
source") and `http-api-contract` ("Conformance backend profile", "The event stream reports the
diagnostic of an attempted client tool call"). `tool_error` is also a documented turn failure
reason in `api/schemas/turn.json`, `api/openapi.yaml` and `api/CONVENTIONS.md`, and the conformance
case `/tool fail example` asserts a failed turn.

The conformance backend already answers a tool message with an empty completion, so a continued
turn terminates normally without new backend fixtures.

## Goals / Non-Goals

**Goals:**

- One failure policy for client and native modes: a tool failure is a result, the turn continues.
- Every stored call gets a linked reply, and the model can correct itself in the same turn.
- Keep historical failed turns readable and the `tool_error` reason representable.

**Non-Goals:**

- No retry, backoff or circuit breaker for repeatedly failing tools; `max_steps` remains the bound.
- No change to the `[tool error]` text format or its redaction rules.
- No removal of `tool_error` from schemas or examples of historical turns.
- No change to assignment disposition or `ask_user` suspension semantics.
- No WebUI change: native-mode turns already continue after tool errors, so the UI handles them.

## Decisions

### 1. Tool failures become results in client mode

The client dispatch mirrors `NativeToolExecutor`: a lookup or invocation exception is converted
with `tool_failure_result`, appended, emitted as `ToolReturned`, added to the working messages and
followed by the next step. Rationale: the failure is model input, the model has the context to
correct it, and mode parity removes a surprising behavioral split.

Alternative considered: fail the turn only for unexpected exceptions and continue for
`ToolArgumentError`/`ToolExecutionError`. Rejected: native mode already treats every exception as a
result, and exception-class classification is brittle for tool authors.

### 2. Sibling calls still execute

After a failed call, the loop invokes and answers every remaining call in the stored call list.
Rationale: each call is an independent request from the model; partial execution would leave calls
without replies or require synthetic ones, and native mode has no batch-level stop.

Alternative considered: stop the batch but continue the turn with skipped replies. Rejected: it
keeps the confusing "Skipped after an earlier tool failure" outcome for calls that could have run.

### 3. Assignment dispositions keep their stop behavior

`finish_assignment` and `yield_assignment` still end the turn, and remaining calls still receive
"Skipped after the assignment disposition." This is a deliberate control signal, not a failure.

### 4. `tool_error` remains a historical contract reason

No schema value is removed (v1 evolution is additive; stored turns still carry the reason).
`api/CONVENTIONS.md` and the turn failure documentation will say that current loops deliver tool
failures as results and that `tool_error` describes turns recorded by earlier releases. The failure
source table keeps its rows for those turns.

### 5. Conformance asserts recovery instead of failure

`/tool fail example` now expects `tool.called`, a `tool.returned` diagnostic and a finished turn,
with no `turn.failed`. The parameterized failure-source case keeps `/fail` only. The conformance
backend itself needs no behavior change.

### 6. Turn status is `finished` when the model completes

No new event type or status is introduced. A turn that saw a tool error but completed normally is
`finished`; the error stays a visible tool message. If the model keeps failing until the step
budget is exhausted, the existing `max_steps_exceeded` failure applies.

## Risks / Trade-offs

- A buggy tool can now consume steps instead of failing fast -> `max_steps` bounds the turn, each
  diagnostic names the cause, and the tool error stays in the transcript and logs for monitoring.
- Clients that keyed on `turn.failed` for tool failures see a finished turn -> documented in the
  contract, conformance covers the new outcome, and the reason remains valid for old turns.
- Sibling calls may have side effects and now always run -> native mode already has this property;
  the stored call list is the model's own request.
- Two capabilities change together -> one delta with shared conformance fixtures keeps them
  consistent.
- A model can loop on the same failing call -> repetition detection and `max_steps` remain; a
  dedicated failure budget is deliberately out of scope.

## Migration Plan

No data migration. Ship core and server together; tool names are unchanged. Historical failed turns
stay readable. Rollback restores the previous failure behavior; turns recorded as finished with a
tool error remain ordinary readable messages.
