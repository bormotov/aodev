# Spec Delta

## MODIFIED Requirements

### Requirement: The event stream reports the diagnostic of an attempted client tool call

An attempted client-mode tool call that fails with a recorded diagnostic SHALL emit `tool.returned`
with the persisted message and the same call id before `turn.failed` with reason `tool_error`. The
return event author SHALL identify the diagnostic's executor. A skipped sibling call SHALL be
represented by its reply in session history. The `tool_result` text SHALL match the plain-language
diagnostic in the linked tool message in the event and in session history.

#### Scenario: A resolved tool invocation raises

- **WHEN** a client observes a terminal invocation failure
- **THEN** it receives a linked diagnostic in `tool.returned` before `turn.failed`
- **AND** the diagnostic author matches session history and the terminal source still identifies the resolved tool

#### Scenario: The client reads a known error after reopening a chat

- **WHEN** a failed invocation has a known safe cause and the client later reads the session messages
- **THEN** the linked tool message contains the same cause in words as the streamed `tool_result`
