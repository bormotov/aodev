# Spec Delta

## MODIFIED Requirements

### Requirement: The inference backend streams completion chunks
An inference backend MUST expose an asynchronous stream of text and reasoning deltas, complete tool calls, and exactly one final chunk with finish reason, optional usage and actual model name. A shared helper SHALL collect the ordered content and metadata.

#### Scenario: Streamed completion
- **WHEN** a backend produces text for a prompt
- **THEN** the consumer receives one or more text-delta chunks in order
- **AND** the stream ends with exactly one final chunk

#### Scenario: Tool-call chunk
- **WHEN** the model requests a tool call
- **THEN** the stream carries a complete tool-call chunk with its name and arguments
- **AND** partial tool-call arguments are not streamed

#### Scenario: Collected completion
- **WHEN** a chunk stream is collected
- **THEN** the resulting completion contains the ordered text and reasoning parts, every tool call and the final finish reason
- **AND** it carries token usage and model name when reported

### Requirement: A turn emits text deltas before the aggregated response
Between `ModelRequested` and `ModelResponded`, a turn MUST emit one `ModelDelta` per text or reasoning delta in order, identifying its part type. `ModelResponded` MUST carry the fully aggregated assistant message.

#### Scenario: Delta ordering
- **WHEN** the backend streams several text deltas during one step
- **THEN** the turn emits one `ModelDelta` per delta in the same order
- **AND** every `ModelDelta` appears after `ModelRequested` and before `ModelResponded`

#### Scenario: Aggregated response
- **WHEN** the deltas for a step have been emitted
- **THEN** `ModelResponded` carries the ordered parts and all tool calls
- **AND** the terminal event is unchanged

## ADDED Requirements

### Requirement: Messages enforce role-specific content
Messages SHALL be immutable role-tagged user, assistant, tool or prompt-only system values. User, tool and system messages accept text parts; assistants accept text and reasoning parts and tool calls. Tool messages require a tool call id. Invalid combinations MUST raise `ValueError`. System messages MUST NOT be stored in sessions or exposed by the API.

#### Scenario: Invalid reasoning in user input
- **WHEN** a user message is constructed with reasoning
- **THEN** construction raises `ValueError`

### Requirement: Reasoning is persisted but not replayed
Content SHALL retain ordered text and reasoning parts, merging adjacent deltas of the same type. The message text accessor SHALL join text only. Prompt construction and backend mappings MUST omit reasoning and unknown parts.

#### Scenario: Prompt after reasoning
- **WHEN** an assistant message with reasoning and text appears in history
- **THEN** a subsequent backend prompt contains its text but no reasoning

### Requirement: Assistant messages carry per-call generation metadata
Each completed model call SHALL attach generation metadata to its assistant message: backend id and optional actual model, open-string finish reason, token usage and elapsed milliseconds measured with the injected clock.

#### Scenario: Tool turn has multiple calls
- **WHEN** a turn invokes a tool and then calls the model again
- **THEN** each resulting assistant message has its own generation metadata
