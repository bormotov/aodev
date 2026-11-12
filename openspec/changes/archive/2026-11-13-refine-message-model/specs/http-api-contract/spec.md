# Spec Delta

## ADDED Requirements

### Requirement: Messages use role-tagged typed content
Session messages SHALL be a discriminated union of user, assistant and tool messages with opaque id and ordered content parts. Text and reasoning parts have a type and text. Assistant messages carry tool calls and optional generation metadata; tool messages require a tool call id. System messages are not exposed. Existing message timestamps remain available.

#### Scenario: Assistant reasoning
- **WHEN** an assistant message contains reasoning and text
- **THEN** the API returns both as distinct ordered typed parts

### Requirement: Unknown content parts remain forward compatible
Clients MUST ignore unknown part types. A server returning an unknown stored part SHALL expose its original JSON object unchanged. Request input MUST accept only text parts.

#### Scenario: Invalid reasoning input
- **WHEN** `createTurn` supplies a reasoning part as user input
- **THEN** the API returns `400 validation_error`

### Requirement: Turn input supports text and typed parts
`createTurn` SHALL accept exactly one of text shorthand or an array of text content parts. The updated content array replaces the earlier string form as the explicitly authorized one-time breaking revision of draft v1.

#### Scenario: Typed user input
- **WHEN** a turn is submitted with text parts
- **THEN** the stored user message contains those parts in order

### Requirement: Generation metadata describes each model call
Assistant generation metadata SHALL include backend id and optionally model, open-string finish reason, usage and duration in milliseconds. Usage contains optional prompt and completion token counts.

#### Scenario: Assistant model call metadata
- **WHEN** an assistant message is produced by a model call
- **THEN** its generation metadata contains the backend id and available reported fields

### Requirement: Reasoning conformance profile
The conformance backend SHALL handle `/think <text>` by producing a reasoning delta and persisted reasoning part before the normal response. `model.delta` SHALL identify text or reasoning; `model.responded` and `tool.returned` SHALL carry their corresponding role-specific messages.

#### Scenario: Conformance reasoning
- **WHEN** a conformance turn uses `/think example`
- **THEN** the stream and persisted assistant message include reasoning `example`
