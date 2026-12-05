# Design

## Context

See [proposal.md](proposal.md). The client branch in `aodev_core.loop` already stores an executor-authored reply, emits `ToolReturned`, then ends with `TurnFailed`. The terminal detail and the tool reply are built separately. `NativeToolExecutor` already delivers an inline error reply, currently using exception text. The HTTP mapper and chat reducer already carry the stored reply.

## Goals / Non-Goals

- Build one safe diagnostic at the execution boundary for each failed call. Reuse that text for the returned result and stored tool message.
- Keep changes scoped to diagnostic text and its propagation through existing call, event, and history fields. Retain the execution and continuation rules for each mode.

## Decisions

1. Define an explicit core contract for a tool failure with a safe explanation. Use controlled text at the tool or dispatch boundary, where the reason is known. Workspace adapters can report absent and ambiguous edit matches, missing targets, permission failures and invalid arguments using fixed wording and safe facts such as an occurrence count. Apply the same policy to lookup and eligibility failures, memory, Skill, system and change-plan tools, and external integration failures where the adapter knows a safe category. Core must stay independent of filesystem and provider adapters.
2. Format executor diagnostics in one place. Retain the `[tool error]` marker, normalize the explanation to one line and bound its size. Translate unexpected or unusable diagnostics to a fixed internal-error explanation. A raw `str(exc)` can contain paths, argument values or upstream bodies even for commonly used exception types. The diagnostic should take its meaning from the explicit safe explanation and preserve the existing operator reporting path.
3. Route malformed resumable `ask_user` calls through the same client failure path. The current validation failure constructs a result that is subsequently overwritten by the generic invocation path. A single failed-call path avoids re-invoking the tool after validation fails and preserves the guarded append that closes any pending siblings.
4. Use the existing `ToolReturned` payload and its persisted message for live display and history. Terminal failure detail is also available to the UI, but lives outside the tool messages projected into model input. Native callbacks should send the formatted reply to the provider through the existing executor path. Add the text guarantee to the OpenAPI description and update the failed-tool example.

## Risks / Trade-offs

- Sanitizing free-form exception text can miss sensitive data. Build public text from approved wording and safe metadata, and exercise unexpected failures with secret-bearing fixtures.
- Multiple replies for a single failure can break tool-to-call pairing. Reuse the existing executor authorship and guarded append. Check the later model request, streamed event and reopened history against the same call ID.
- Process output with a nonzero exit status already has result semantics for `exec` and `shell`. Apply the diagnostic policy to invocation failures such as malformed arguments or launch failures and cover the normal result behavior in verification.

## Migration Plan

Deploy through the regular release process. New failures use the updated text in the existing fields, and prior replies remain readable. Redeploying the prior version restores its previous behavior for new calls.
