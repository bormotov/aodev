## ADDED Requirements

### Requirement: Failed client tool calls have recorded replies

When lookup or invocation of a client-mode tool fails, the loop SHALL persist a short executor-authored diagnostic linked to the call id before reporting terminal `tool_error`. The failure SHALL retain its existing detail and source semantics. The loop SHALL write the diagnostic and any skipped sibling replies together through the guarded append.

#### Scenario: A client tool fails in a batch

- **WHEN** a client-mode tool call fails after the assistant's call list was stored
- **THEN** the loop records the failure and records a skipped reply for each remaining call in that list
- **AND** the remaining calls are never invoked, and successful earlier results stay in history
- **AND** the next turn has a linked reply for each stored call

#### Scenario: An unknown tool is requested

- **WHEN** the tool registry cannot resolve a client-mode call
- **THEN** the loop records an executor diagnostic and ends the turn with `tool_error`
