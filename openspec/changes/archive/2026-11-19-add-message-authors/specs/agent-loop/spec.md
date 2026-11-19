# Spec Delta

## ADDED Requirements

### Requirement: Transcript messages identify their producers

Every user, assistant, and tool message SHALL carry an immutable author identity made up of a kind and an opaque id. Prompt-only system content remains outside the transcript. The loop SHALL preserve caller-provided user authorship and use the turn's agent identity for all assistant messages, including tool calls.

#### Scenario: Prepared user input

- **WHEN** the loop receives a prepared user message, including one already persisted by the caller
- **THEN** the message keeps the supplied human author in history

#### Scenario: Backend override

- **WHEN** a turn uses a different backend for one generation
- **THEN** its assistant messages still carry the turn's configured agent identity

### Requirement: Tool result authors come from the executing producer

Returned tool content SHALL use the author identity of the resolved tool producer. The tool identity SHALL incorporate its source. A subagent executing as a tool SHALL be identified as the producer in that tool context. Result-to-call linkage SHALL continue to use the call id.

#### Scenario: Same name across tool sources

- **WHEN** tools with the same name are executed from two distinct sources
- **THEN** their results have distinct tool author identities
- **AND** each result keeps the id of its originating call

#### Scenario: Agent invoked as a tool

- **WHEN** an agent invokes a subagent through a tool registration
- **THEN** the returned message identifies the subagent in its tool context
- **AND** the assistant message containing the call identifies the invoking agent

#### Scenario: Native callback diagnostic

- **WHEN** the native callback executor persists an error response that it generated
- **THEN** the diagnostic identifies the runtime producer
- **AND** the result retains the call id and existing native continuation behavior

### Requirement: Terminal outcomes preserve recorded authorship

A failed or cancelled turn SHALL retain the authors of its already-persisted messages.

#### Scenario: Turn cancelled after a message was stored

- **WHEN** a turn is cancelled after its input or other messages have been stored
- **THEN** each retained message keeps its original author
