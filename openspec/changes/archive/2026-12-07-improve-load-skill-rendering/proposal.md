# Proposal

## Why

A `load_skill` tool call reaches the chat transcript with only an opaque registry ID such as
`disk-e86a5db645dbe47092ca98db`, so the collapsed call row says just `load_skill`. The result row
shows a fragment of the skill body but never names the loaded skill. Readers cannot tell which
Skill was read, especially for disk, project, workspace, or built-in Skills whose IDs are not part
of the session's managed Skill values.

## What Changes

- Add an optional harness-resolved `label` to tool calls in assistant messages and `tool.called`
  events, and persist it with the assistant message. The label is response-only display metadata,
  never model input and never part of the call arguments.
- Resolve `load_skill` labels from the turn's effective Skill set (managed, disk, project,
  workspace, and built-in definitions) and show `load_skill: <skill name>` in the collapsed call
  row.
- Use the same label in the linked result row: `load_skill: <skill name>: <first result line
  fragment>`.
- Resolve older unlabeled `load_skill` calls from the session's current Skill context when history
  is read, so existing chats name the Skill without rewriting stored messages. If the Skill cannot
  be resolved, the call keeps its `skill_id` fallback.
- Add a small tool opt-in (`call_label`) so tools can name their target without WebUI special
  cases. Implement it for `load_skill` in this change.
- Improve client-side argument previews for other tools whose primary argument is already readable:
  `query` (search tools), `url`/`urls` (content and extraction tools), and `title` (board card
  creation). Keep the opaque `skill_id` as the fallback preview for historical calls that carry no
  label.
- Advertise the additive `tool-call-labels` capability and cover the payload shape and persistence
  in conformance.
- Out of scope: attaching names to opaque IDs that require extra reads, such as memory entries,
  board cards, and change requests. Those tools do not have registry names and are not changed
  here.

## Capabilities

### New Capabilities

_None._

### Modified Capabilities

- `agent-loop`: tool calls may carry a harness-resolved display label computed from the resolved
  tool; the label does not change arguments, prompts, or execution, and `load_skill` labels with
  the winning Skill name.
- `http-api-contract`: assistant message tool calls and `tool.called` payloads may include an
  optional `label`; servers advertising `tool-call-labels` persist and return it in history.
- `webui`: transcript call and result rows show the server label when present, with `load_skill`
  reading `load_skill: <name>` and `load_skill: <name>: <first line>`, and readable argument
  previews cover the added scalar arguments.

## Impact

- `api/openapi.yaml`, `api/schemas/message.json`, `api/schemas/event.json`,
  `api/schemas/info.json`; regenerate pydantic DTOs and WebUI API types.
- `py/packages/core`: `ToolCall`, an optional label protocol, the agent loop, and `LoadSkillTool`.
- `py/packages/store`: assistant tool-call JSON round-trip, including rows written before this
  change.
- `py/packages/server`: message and event mapping, capability advertisement, and the conformance
  backend fixture.
- `api/conformance`: capability inventory plus a gated tool-call label test.
- `web/src/features/chat`: call/result labels, argument previews, tests, and the screenshot
  conversation fixture.
- No database schema version bump: the existing `tool_calls` JSON column stores the optional key,
  and rows without it read as unlabeled unless a read-time `load_skill` fallback resolves them from
  the current session Skill context. Older code ignores the key while reading.
- No new dependencies.
