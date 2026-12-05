# Spec Delta

## MODIFIED Requirements

### Requirement: Base path and content conventions

The default API base path SHALL be `/v1`. The versioned Memory write operations and command-aware turn submission SHALL use `/v2`. Request and response bodies SHALL be JSON in UTF-8, except the event stream which uses `text/event-stream`.

#### Scenario: Base path is /v1

- **WHEN** `openapi.yaml` is parsed
- **THEN** the versioned Memory write operations and command-aware turn submission resolve under `/v2` and the other operations under `/v1`

#### Scenario: Event stream uses text/event-stream

- **WHEN** the `streamTurnEvents` operation is inspected
- **THEN** its response content type is `text/event-stream`

## ADDED Requirements

### Requirement: Versioned turn submission interprets plain slash text

`submitSessionInput` at `POST /v2/sessions/{session_id}/turns` SHALL accept the `createTurn` input shape. It SHALL apply the session command parsing and escaping rules to `text`. Command input SHALL use the same admission, response and event contract as structured invocation. Ordinary input SHALL return the existing `202 Turn` with Location. The `/v1` turn submission SHALL retain literal input and its existing response contract.

#### Scenario: Plain and structured command inputs agree

- **WHEN** a caller submits `{"text":"/search release notes"}` or invokes `search` with arguments `release notes` in an equivalent session context
- **THEN** both run the same action with the same result shape and produce the same kind of invocation receipt and events
- **AND** an unknown command in either input form returns the same problem code

#### Scenario: Escaped text and typed content are literal

- **WHEN** a caller sends `text` beginning with `//` or sends `content` containing text parts beginning with a slash
- **THEN** the escaped shorthand removes one leading slash and typed content preserves its parts
- **AND** both start ordinary turns without command provenance

#### Scenario: Ordinary text retains turn options

- **WHEN** a caller sends ordinary text, a bare slash, a slash followed immediately by whitespace, or escaped text with ordinary turn overrides
- **THEN** the request uses normal turn validation, overrides and event streaming

#### Scenario: Slash command input rejects turn overrides

- **WHEN** command-aware shorthand dispatches a command and contains nonempty `overrides`
- **THEN** the response is `400 validation_error` before command admission
