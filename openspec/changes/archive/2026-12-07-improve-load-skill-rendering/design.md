# Design

## Context

See `proposal.md` for the motivation. The relevant current state:

- `aodev_core.domain.ToolCall` is a frozen value of `id`, `name`, and `arguments`. Assistant
  messages persist the calls as JSON in the existing `tool_calls` column, and the HTTP mapper
  serializes them directly.
- `LoadSkillTool` is built once per turn from the turn's effective Skill set, so it already holds
  the authoritative Skill ID to name mapping.
- A session response exposes only managed Skill values under `agent.skills`. Disk, workspace,
  project, and built-in Skill IDs are resolved at turn time and are not otherwise available to the
  WebUI. The contextual Skill catalog also uses different project-scoped IDs from live resolution.
  A client-only lookup therefore cannot meet the request, especially for the `disk-...` ID in the
  reported case.
- The loop has two tool paths: client mode persists one assistant message containing all calls
  before executing them; native mode persists an assistant message per streamed call. Both emit
  `tool.called` and `model.responded`.
- The WebUI builds live rows from `tool.called` events and reloaded rows from stored assistant
  messages, so any display fact that should survive a reload must be persisted on the message.

## Goals / Non-Goals

**Goals:**

- Name the loaded Skill in both the live and reloaded transcript.
- Keep the display mechanism generic enough for other tools to opt in later.
- Keep the contract additive and avoid a session database migration.
- Keep the label out of model prompts, tool arguments, and tool execution.

**Non-Goals:**

- Resolving names for memory entries, board cards, change plans, or other records whose display
  name requires an extra store read.
- Changing `load_skill` arguments from IDs to names or otherwise changing the model-facing tool.
- Changing CLI transcript output.
- Reworking result content detection or expanded rendering.

## Decisions

### Persist the label on the tool call

Add `label: str | None = None` to `ToolCall` and carry it in assistant messages and `tool.called`.
The loop computes it from the resolved tool before persisting the assistant message.

Why:

- The effective Skill set exists only inside the turn. Persisting the result keeps history stable
  if a Skill is later renamed, detached, or made unreachable.
- Live and reloaded transcripts then render the same label without a second lookup.

Alternatives rejected:

- **WebUI lookup from `agent.skills`**: covers managed Skills only and misses the reported disk
  Skill case. It also cannot see built-in or project definitions.
- **WebUI lookup through the contextual Skill catalog**: its project-scoped IDs differ from live
  resolution IDs, and it needs scope selectors the transcript does not have.
- **Embed the name in the tool result text**: changes model-facing content and still does not label
  the call row.
- **Change the tool argument to a name**: mutates the model-authored call and loses the exact
  registry reference the tool currently uses.

The field is called `label` because it is the short display label for the call target, matching
the existing participant `label` concept. It is not a name: other tools may label a call with a
query, URL, or title.

### Resolve older unlabeled calls on read

Messages written before this change have no persisted label. The API read path resolves an
unlabeled `load_skill` call from the session's current Skill context and includes the result as a
response-only `label`; it does not rewrite the stored message or its arguments. The lookup is
skipped when the page contains no unlabeled `load_skill` call. If discovery fails or the Skill ID
no longer resolves, the call stays unlabeled and the WebUI keeps the `skill_id` fallback.

Why:

- Readers opening existing conversations see the Skill name without a database migration or a
  history rewrite.
- The lookup uses the same workspace, project, managed, and built-in discovery as a live turn, so
  the resolution is consistent with what the session can currently load.
- A stored label always wins; the fallback only fills a missing value.

The trade-off is that an old row's name reflects the current registry. A renamed or removed Skill
may leave the row unlabeled, which is preferable to inventing a name or failing the read.

### Opt in through a synchronous tool hook

Add an optional core protocol with `call_label(call) -> str | None`. The loop resolves the tool,
checks for the hook, catches lookup failures, and applies the result with `dataclasses.replace`.
`LoadSkillTool` implements it by returning the selected Skill's name; an unknown ID returns
`None` and the existing tool error is unchanged.

Why:

- The tool owns the mapping from its arguments to a human-readable target. The WebUI and the loop
  stay free of tool-specific switches.
- A synchronous hook cannot delay or fail a turn. Labels are display metadata, so they must never
  become a new failure mode or perform I/O.
- Tools that lack the hook keep the existing call shape.

Alternatives rejected:

- **Hardcode `load_skill` in the loop or WebUI**: duplicates knowledge and does not generalize.
- **Async label lookup**: would add store or network I/O to every call and make label failures a
  turn concern.

### Label before persisting, in both tool paths

In client mode, label every call when the assistant message is constructed, then reuse those
objects for `ToolCalled` and `model.responded`. In native mode, label the single streamed call
before the per-call assistant message is persisted, then reuse it for the event and completion.

Tool resolution already happens for execution and is a pure registry lookup, so computing labels
at message construction is safe. Label lookup does not consume a step and does not invoke the
tool. The scrubbed call is the base object; the label is computed from the original call so a
sensitive tool that strips arguments cannot accidentally expose them through a label.

### Keep persistence in the existing JSON column

Write `label` into the existing `tool_calls` JSON only when it is non-null. Readers default a
missing key to `None`. Update both store decode paths and the message codec.

Why:

- This is additive JSON metadata, not a column change, so no session schema version or migration
  is needed.
- Rows written before this change read as unlabeled.
- Older readers ignore the extra key. Assistant messages are not rewritten during normal use, so a
  downgrade still displays them; a rewritten row would drop the label, which is acceptable.

### Keep the label out of inference input

The inference adapters already select `id`, `name`, and `arguments` when building provider
payloads. No adapter should serialize the whole call object. Add a regression test for a labeled
call conversion so a future refactor cannot leak display metadata into a model request.

### Compose WebUI labels without changing unrelated result rows

- `TranscriptToolCall` prefers `call.label` over its argument-derived preview and renders
  `<name>: <label>`.
- `resultCallNames` becomes a map from tool message ID to a call prefix: `<name>: <label>` when
  labeled, otherwise `<name>`. `TranscriptToolResult` appends its first-line preview, producing
  `<tool>: <label>: <first line>` for `load_skill` and leaving `read`, `exec`, and other tools with
  their current result prefixes.
- Extend the argument preview keys with `query`, `url`, `urls`, and `title`, and keep `skill_id` as
  the fallback for historical calls without a label.

The expanded arguments stay unchanged, including the original opaque ID.

### Make the capability testable in conformance

Add `tool-call-labels` to the base capability set. The conformance permissive tool implements the
hook by returning its trimmed `raw` argument, so `/tool echo hello` produces a deterministic
label. A gated conformance test checks the event, the stored assistant message, and history. Real
Skill labeling is covered by core and server unit tests, which can attach a Skill without network
or model access.

## Risks / Trade-offs

- **Stale label after a Skill rename** → The transcript is immutable by design. A label records
  what was loaded at call time; later definitions do not rewrite history.
- **Untrusted label text** → Labels come from Skill names or tool arguments and render as literal,
  truncated text. The full arguments remain available on disclosure. The hook must not include
  secrets.
- **Duplicate resolution per call** → The lookup is cheap and side-effect free. It is not a second
  invocation. Async or expensive lookups are explicitly out of scope.
- **Conformance stub labels a `raw` value** → This is a fixture for the contract shape, not a
  product behavior. Unit tests cover the real `load_skill` mapping.
- **Older code drops the label on rewrite** → Assistant messages are not rewritten in normal
  operation. The loss is display-only and only affects a downgrade path.
- **Read-time fallback follows the current registry** → Older `load_skill` calls resolve names from
  the session's current workspace, project, managed, and built-in Skill context. A renamed or
  removed Skill may therefore show no label; the original `skill_id` remains in the arguments.

## Migration Plan

- Additive change: no data migration, backup rotation, or schema version bump.
- Regenerate pydantic DTOs from `api/schemas` and WebUI types from `api/openapi.yaml` before
  running tests.
- Deploy API, core, store, server, and WebUI from the same revision. Rollback is a code revert;
  rows containing `label` remain readable because older readers ignore the key.
