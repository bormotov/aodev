# Design

## Context

`AgentLoop` currently uses the turn's human-input adapter and the backend's client tool mode to register `ask_user`. The HTTP `TurnRunner` supplies the adapter and persists suspended requests through `UserInputStore`. The `user-input` flag in server info describes HTTP support. For example, a session on a native-tool backend still lacks the client-mode tool. The CLI wiring supplies no adapter.

The installed `using-memory` guide shows how composition can add a discovered built-in Skill to the effective turn configuration. The loop publishes Skill summaries in the initial model request and serves their Markdown bodies through `load_skill`. See the [proposal](proposal.md), [Skills delta](specs/skills/spec.md) and the [user-input specification](../../../specs/agent-user-input/spec.md).

## Goals / Non-Goals

Offer a small, situation-based Skill summary and serve the body on demand through the existing loader. Keep maintenance of the guidance in the shipped Markdown. Runtime work is limited to selecting the guide for an eligible turn. See the proposal for scope.

## Decisions

### Use the installed built-in layer

Use `py/packages/server/src/aodev_server/built_in_skills/.agents/skills/asking-the-user/SKILL.md` with the qualified reference `/!/asking-the-user`. The name describes the task and follows the existing `using-memory` convention. Write a situation-based description such as “When an unresolved decision or missing fact could materially change the work and you are deciding whether or how to ask the user.” Keep the body focused on judgment and use the current tool description and schema to verify terminology.

Use live discovery and the configured root order. Compose the guide after ordinary Skill and integration resolution, preserving any effective same-name entry and its origin. Append the discovered guide and its origin to the transient turn configuration. This keeps the summary and loader on the same definition and respects custom or empty built-in roots. Persisted default attachments would require migration and would expose the guide to turns that lack the tool.

### Use per-turn eligibility

Use the HTTP runner's human-input context and checkpoint availability to pass a turn-local signal to `resolve_turn_capabilities`. Derive it from `ask_user_available` with the same adapter and selected backend mode used by the loop, and require the runner's existing `UserInputStore` path. This accounts for both backend selection and the runner's ability to save a wait. Leave the signal false for CLI wiring and any caller without an eligible human-input path. Apply the same resolution on resumed turns. Explicit Skill references continue through normal resolution. A server-wide capability flag would offer the guide in turns where the model cannot call the tool. Keep the existing `ask_user` registration and execution path intact.

### Check delivery separately from model judgment

Extend the shipped Skill test pattern in `test_skill_discovery.py`. Read the discovered description and body, use inline-code identifiers for explicit tool names, and validate those references against actual tool specs on the eligible path, including `ASK_USER_TOOL_SPEC`. Require the expected `ask_user` reference and verify the check rejects an unknown name. A scripted backend can verify the summary, on-demand load and tool availability in the same request without depending on model judgment.

For model evaluation, use ordinary prompts on a regular server and a disposable session. Run the cases with the smallest available supported model that can complete a normal client-mode tool round trip, and record the model ID, backend or template, and observed behavior. The built-in stub can show the prompt wiring but echoes text, and the conformance fixture emits predetermined calls. The model evaluation requires an inference model.

## Risks / Trade-offs

- A small model may skip the Skill or ask when the answer is already available. Use a short frontmatter description, and observe both Skill loading and the resulting decision in the manual cases.
- Dismissal is a normal result delivered to the model. Check whether the agent explains its assumption when it continues and identifies the missing decision when it stops.

## Migration Plan

Ship the guide in the server distribution and verify that the installed default root resolves it independently of the launch directory. On upgrade, reopen an existing agent and session and verify that the next eligible turn offers the guide from the new installation. Saved references carry forward. Rollback restores the previous installation's files and turn composition.
