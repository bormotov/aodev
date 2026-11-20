# Spec Delta

## ADDED Requirements

### Requirement: Model events use transcript producer identity

The loop SHALL use the turn's agent identity for model requests, text and reasoning deltas, and assistant messages, including in native mode. Each model response event SHALL expose the author of its persisted assistant message.

#### Scenario: Generation uses a backend override

- **WHEN** a turn uses a backend override and streams text or reasoning
- **THEN** its model request, deltas, and stored assistant response all identify the same turn agent

### Requirement: Tool events identify both sides of execution

In client and native modes, the loop SHALL report the invoking agent and any resolved source-qualified executing producer before invoking a tool. A tool return event SHALL expose the author of the stored result. The loop SHALL preserve the existing distinction between tool output and diagnostics produced by the native executor.

#### Scenario: Subagent output uses its registration identity

- **WHEN** an agent invokes a subagent through a tool registration
- **THEN** the call event identifies the invoking agent and the subagent in its tool context
- **AND** the return event and stored tool message identify that same executing producer

#### Scenario: Native executor synthesizes a diagnostic

- **WHEN** a native callback produces an executor-generated diagnostic after an invocation error
- **THEN** the call event identifies the resolved tool, when available
- **AND** the return event and stored diagnostic identify the native executor and retain the call id
- **AND** generation can continue using the diagnostic

### Requirement: Terminal agent-loop failures name their source

Every newly reported terminal failure from the loop SHALL include the source defined by the HTTP contract's failure reason table. The loop SHALL preserve existing failure reasons, error kinds, and prior persisted messages.

#### Scenario: Backend fails during generation

- **WHEN** model generation fails with a backend error
- **THEN** the terminal failure carries `backend_error`, the existing backend error kind, and the same author identity as the model request

#### Scenario: A resolved client-mode tool fails

- **WHEN** a resolved client-mode tool raises during invocation
- **THEN** the terminal failure carries `tool_error` and the executing identity from the tool call event

#### Scenario: Client-mode registry cannot resolve the tool

- **WHEN** the model calls a name unknown to the client-mode registry
- **THEN** the turn fails with `tool_error` and identifies the registry as its source

#### Scenario: A turn exhausts its step budget

- **WHEN** a client-mode or native-mode turn exhausts its step budget
- **THEN** the terminal failure carries `max_steps_exceeded` with the turn agent as its source

#### Scenario: A session operation fails

- **WHEN** a session lookup, guarded append, or other storage operation fails
- **THEN** the terminal failure retains the corresponding reason and identifies the responsible store as its source
