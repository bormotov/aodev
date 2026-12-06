# Spec Delta

## MODIFIED Requirements

### Requirement: Message listing
The API SHALL expose `listMessages` for a session in ascending order with cursor pagination. An assistant record SHALL be listed only if it has at least one nonempty text or reasoning part, an unsupported content part, a tool call, a positive reported input or output token count, or an explanatory finish reason. Empty or whitespace-only text and reasoning parts MUST NOT make the record visible on their own. An explanatory finish reason is a nonblank `generation.finish_reason` other than `stop`. Internal metadata alone MUST NOT make the record visible.

#### Scenario: listMessages is ascending
- **WHEN** `listMessages` is invoked
- **THEN** messages are returned in ascending order

#### Scenario: Assistant record carries only internal metadata
- **WHEN** an assistant record has empty content, no tool calls, absent or zero token counts, and a missing, blank, or `stop` finish reason
- **THEN** the record is omitted from history regardless of backend, model, or duration

#### Scenario: Assistant record carries only empty reasoning
- **WHEN** an assistant record has only empty or whitespace-only text and reasoning parts, no tool calls, absent or zero token counts, and a missing, blank, or `stop` finish reason
- **THEN** the record is omitted from history

#### Scenario: Assistant record carries a tool call without arguments
- **WHEN** an assistant record has empty content and a tool call with empty arguments
- **THEN** history returns the record with the tool call, including its name and ID

#### Scenario: Assistant record reports token consumption
- **WHEN** an assistant record has empty content, no tool calls, an ordinary `stop` finish reason, and positive input or output token consumption
- **THEN** history returns the record with its generation usage

#### Scenario: Assistant record reports an explanatory finish reason
- **WHEN** an assistant record has empty content, no tool calls, no token consumption, and a finish reason such as `length` or `interrupted`
- **THEN** history returns the record with that reason and any available interruption details

### Requirement: Turn result is the session messages
The authoritative result of a turn SHALL be its visible session messages, readable through `listMessages` at any time, including after the event stream is gone.

#### Scenario: Messages readable after stream ends
- **WHEN** a turn has ended and its event stream is gone
- **THEN** the turn's visible messages are still readable via `listMessages`
