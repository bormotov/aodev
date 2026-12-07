# Tasks

## 1. Contract and generated artifacts

- [x] 1.1 Add an optional nonempty `label` to `ToolCall` in `api/schemas/message.json` and to the `tool_call` payload in `api/schemas/event.json`, describing it as harness-resolved display metadata that is not model input; verify `just api-lint` passes.
- [x] 1.2 Mirror the optional `label` in `api/openapi.yaml` for the message `ToolCall` schema and the inline `tool.called` tool call; verify `just api-lint` passes.
- [x] 1.3 Add `tool-call-labels` to the capability enum and description in `api/openapi.yaml` and `api/schemas/info.json`, and add it to the known capability set in `api/conformance/tests/test_info.py`; verify `uv run --package aodev-devtools aodev-devtools api gen-system-info` and `just api-lint` pass.
- [x] 1.4 Regenerate the pydantic DTOs with `uv run --package aodev-devtools aodev-devtools api gen-models` and the WebUI types with `just web-gen`; verify `just api-lint` and `just web-gen-check` pass.

## 2. Core label mechanism

- [x] 2.1 Add `label: str | None = None` to the core `ToolCall` value and add an optional `LabeledTool` protocol with a synchronous `call_label(call) -> str | None` in `aodev_core/protocols.py`; verify the core test suite imports and existing tool-call tests still pass.
- [x] 2.2 Implement `LoadSkillTool.call_label` so it returns the resolved Skill name for an attached ID and `None` for an unknown or non-string ID; add a unit test covering both outcomes.
- [x] 2.3 Label calls in both client and native loop paths before the assistant message is persisted, reuse the labeled calls for `tool.called` and `model.responded`, and swallow label lookup errors without failing the turn; verify the existing load-skill loop tests assert the `load_skill` label on the emitted call and stored assistant message.
- [x] 2.4 Add loop coverage for an unlabeled tool and for label lookup failure, verifying the calls keep their prior shape and the turn result is unchanged.
- [x] 2.5 Add an inference conversion regression test proving a labeled tool call projects only its id, name, and arguments and never sends the label to a backend.

## 3. Message persistence

- [x] 3.1 Write a non-null `label` in the assistant `tool_calls` JSON and read it back with a missing key defaulting to `None` in `aodev_store/sqlite.py` and `aodev_store/message_codec.py`; verify a store round-trip preserves the label.
- [x] 3.2 Extend the store contract test with a labeled `ToolCall` and a legacy JSON row without a label; verify both read correctly and that unlabeled storage omits the key.

## 4. Server mapping and capability

- [x] 4.1 Map the core `ToolCall.label` into the `tool.called` event payload and advertise `tool-call-labels` from `advertised_capabilities`; verify a server test asserts the event field and `getInfo` capability.
- [x] 4.2 Implement the label hook on the conformance permissive tool so `/tool echo hello` deterministically labels the call `hello`; verify an existing `/tool echo` turn emits the label in `tool.called`.
- [x] 4.3 Update `AGENTS.md` with the optional tool-call label behavior, its display-only nature, and the `tool-call-labels` capability; verify the text matches the implemented behavior.
- [x] 4.4 Resolve older unlabeled `load_skill` calls from the session's current Skill context when serving message history, without rewriting stored rows, and verify a server test covers a disk Skill and leaves the stored call unchanged.

## 5. Conformance

- [x] 5.1 Add `api/conformance/tests/test_tool_call_labels.py`, gated on `tool-call-labels`, covering a labeled `/tool echo hello` call in `tool.called`, the linked assistant message, and history, and validating messages against the message schema.
- [x] 5.2 Run `uv run python scripts/conformance_py.py` and verify the new test passes against the conformance profile alongside the existing suite.

## 6. WebUI rendering

- [x] 6.1 Make `TranscriptToolCall` prefer a call's server `label` over its argument preview, and make the result prefix use `<tool>: <label>` when the matching call is labeled while leaving unlabeled result prefixes unchanged; verify transcript tests for the `load_skill: <name>` call row and `load_skill: <name>: <first line>` result row.
- [x] 6.2 Extend the client argument preview to `query`, `url`, `urls`, `title`, and the `skill_id` fallback, and add tests for a search query, a URL list, a title, and an unlabeled historical `load_skill` call.
- [x] 6.3 Thread the label through the live draft reducer and add a reducer test proving `tool.called` keeps the label and the linked result still resolves the call prefix.
- [x] 6.4 Add a labeled `load_skill` call and result to the conversation fixture in `web/scripts/web-shots.mjs`, then run `just web-shots` and inspect the conversation images for the new row and result labels.
- [x] 6.5 Show each disk Skill's opaque registry ID at the end of its source row as `(skill_id: <skill_id>)`, and verify the Skills test and screenshot.

## 7. Integration verification

- [x] 7.1 Run `just api-lint`, `just py-lint`, and `just py-test`; verify all pass.
- [x] 7.2 Run `just web-gen-check`, `just web-lint`, and `just web-test`; verify all pass.
- [x] 7.3 Run the focused change-plan-free conformance test against a started conformance server using the command documented in the new test module, and verify it passes.

## Workflow follow-up

- Archive the change after review and after the implementation and verification tasks are complete.
