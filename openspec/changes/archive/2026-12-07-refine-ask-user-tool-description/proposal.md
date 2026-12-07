# Proposal

## Why

The model-facing description of `ask_user` currently says only that the tool is for a decision or missing information. It leaves the decision policy implicit, so a model can guess on material uncertainty or treat waiting for the user as an abnormal outcome. The description should make it explicit that material uncertainty must be resolved by asking, that pausing is expected, and that assumptions are acceptable only for minor details.

## What Changes

- Replace the `ask_user` tool description with guidance that:
  - directs the model to ask whenever missing information or uncertainty could materially affect scope, externally observable behavior, compatibility, or acceptance criteria;
  - treats waiting for the user as a normal part of the workflow rather than an error;
  - forbids making material decisions or guessing on the user's behalf;
  - permits reasonable assumptions for minor details when the assumptions are recorded.
- Keep one short sentence for call mechanics: single- or multiple-choice questions with short option labels, plus a free-text answer path for every question.
- Add a regression test asserting that the advertised description carries both the material-uncertainty policy and the call mechanics.
- Do not change the tool name, JSON parameter schema, registration eligibility, durable request/answer behavior, built-in `asking-the-user` Skill, HTTP API, or conformance fixtures.

## Capabilities

### New Capabilities

- None.

### Modified Capabilities

- `agent-user-input`: adds a requirement that the advertised tool description communicates the material-uncertainty decision policy and that waiting is expected.

## Impact

- `py/packages/core/src/aodev_core/user_input.py` (`ASK_USER_TOOL_SPEC.description`).
- `py/packages/core/tests/test_user_input.py` (description regression coverage).
- No API contract or OpenAPI change: tool descriptions are model-facing and are not part of the HTTP surface.
- No new dependencies.
