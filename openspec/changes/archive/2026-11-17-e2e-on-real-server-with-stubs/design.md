# Design

## Context

The e2e suite already runs against the real Python server with the `conformance`/stub
backend (see `simplify-webui-look-and-feel`). The backend deterministically drives echo,
reasoning (`/think`), tool calls (`/tool`), failure (`/fail`) and held turns (`/slow`), so
every scenario is reproducible without a model. The one thin spot is generation metadata:
the stub emits an empty `Done()`, so `loop.py` builds `GenerationInfo` with only
`backend_id` (plus `duration_ms`); `model`/`finish_reason`/`usage` are absent, and the
tool-call path sets even less than the text path. See `proposal.md` — Why.

## Goals / Non-Goals

**Goals:**

- Make generation metadata reproducible and complete (model, finish reason, usage) so
  e2e can assert it without a real model.
- Report the same generation shape for text-reply and tool-call turns.

**Non-Goals:**

- Re-running or restructuring the e2e migration (already done in the sibling change).
- Real-model inference or real token accounting — placeholders are enough.
- Changing the v1 API contract (`GenerationInfo` already exists there).

## Decisions

- **Generation metadata is reported by the stub, assembled by the loop.** The stub's
  completion carries a stable `model`, `finish_reason` and `usage` (the `stub-components`
  delta); the loop folds these into `GenerationInfo` for every assistant message. This
  keeps the contract-observable output (generation on a message) driven by the backend's
  completion, matching how real backends report it. _Alternative:_ have the loop invent
  generation fields — rejected because generation must reflect what the backend reported.

- **One generation shape for both turn kinds.** The text-reply path and the tool-call
  path in `loop.py` both populate `GenerationInfo` from the completion, so a tool-call
  message is not thinner than a reply. _Alternative:_ leave tool-call generation minimal —
  rejected because e2e asserts the same label regardless of turn shape.

- **Placeholders satisfy `usage`.** Fixed, deterministic usage values are enough for
  assertion and avoid coupling to real tokenizers. _Alternative:_ real counts — rejected
  as non-deterministic and out of scope.

- **The generation label shows the finish reason with the rest of the metadata.** The
  `webui` requirement is extended (delta in this change) so the visible label renders
  backend, model, finish reason and token usage together, which lets the e2e assert the
  whole label instead of the backend id alone. _Alternative:_ assert `finish_reason` only
  at the data level — rejected once the task wording and the `webui` requirement were
  reconciled: the label is the visible surface of the metadata the task targets.

## Risks / Trade-offs

- [Stub and conformance backends both emit completions and could drift] → keep the
  generation fields in both, covered by the `stub-components` scenarios.
- [Loop change could affect real backends' generation output] → the loop only reads the
  completion's existing fields, so real backends are unaffected; covered by loop tests.

## Migration Plan

1. Extend the stub/conformance completions to report `model`/`finish_reason`/`usage`.
2. Align the loop's `GenerationInfo` across text and tool-call paths; add tests per
   `specs/stub-components/spec.md`.
3. Strengthen the chat e2e generation assertion; run `just web-e2e` green.
   Rollback = revert the stub/loop change; the suite still passes on the thinner label.

## Open Questions

- Whether real-token usage is ever needed (currently placeholders suffice).
- Whether the fake server (`scripts/e2e-server.mjs`) is kept for future real-timeout
  edge scenarios or removed now that the suite runs on the real server.
