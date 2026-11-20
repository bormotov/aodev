# Spec Delta

## MODIFIED Requirements

### Requirement: The prompt is built from the agent, recalled memory and session history

A turn SHALL load the session, append the user message to its history, recall memory exactly once
with the user input as the query and a default limit of three records, and build the backend prompt
from the agent system prompt, one system message containing the recalled memory, and the session
history in order. The successful recall event SHALL carry the configured memory implementation's
stable author identity of kind `memory`. Recalled records SHALL remain transient.

#### Scenario: Prompt composition

- **WHEN** a turn starts with a user input
- **THEN** memory is queried exactly once with that input and a limit of three
- **AND** the prompt begins with the agent system prompt followed by one system message containing
  the recalled records
- **AND** the prompt then contains the session history ending with the new user message

#### Scenario: Multi-turn history growth

- **WHEN** a second turn runs in the same session
- **THEN** its prompt contains the user and assistant messages from the first turn before the new
  user message

#### Scenario: Recall succeeds, including an empty result

- **WHEN** the configured memory implementation returns records or an empty result
- **THEN** the recall event identifies that implementation with kind `memory` and the same opaque
  id across turns and restarts
- **AND** the recall creates no transcript message or participant

### Requirement: Terminal agent-loop failures name their source

Every newly reported terminal failure from the loop SHALL include the source defined by the HTTP
contract's failure reason table. The loop SHALL preserve existing failure reasons, error kinds, and
prior persisted messages.

#### Scenario: Backend fails during generation

- **WHEN** model generation fails with a backend error
- **THEN** the terminal failure carries `backend_error`, the existing backend error kind, and the
  same author identity as the model request

#### Scenario: A resolved client-mode tool fails

- **WHEN** a resolved client-mode tool raises during invocation
- **THEN** the terminal failure carries `tool_error` and the executing identity from the tool call
  event

#### Scenario: Client-mode registry cannot resolve the tool

- **WHEN** the model calls a name unknown to the client-mode registry
- **THEN** the turn fails with `tool_error` and identifies the registry as its source

#### Scenario: A turn exhausts its step budget

- **WHEN** a client-mode or native-mode turn exhausts its step budget
- **THEN** the terminal failure carries `max_steps_exceeded` with the turn agent as its source

#### Scenario: A session operation fails

- **WHEN** a session lookup, guarded append, or other storage operation fails
- **THEN** the terminal failure retains the corresponding reason and identifies the responsible store
  as its source

#### Scenario: Memory recall fails

- **WHEN** a memory recall exception ends the turn
- **THEN** the loop emits one terminal failure with the existing reason classification, including
  `storage_error` for ordinary recall exceptions, and identifies the configured memory
  implementation using the same author identity as a successful recall
- **AND** the user message remains in history, and the loop emits neither a successful recall
  nor a model request
