# Spec Delta

## ADDED Requirements

### Requirement: The HTTP server configures logging through the shared operation
`aodev serve` SHALL call the shared logging setup exactly once at startup and MUST leave library modules free of sink configuration. The HTTP server's own framework MUST NOT install a second set of sinks; its standard-library log records SHALL be routed into the shared logger.

#### Scenario: One set of sinks
- **WHEN** the server starts
- **THEN** records appear once in the configured file
- **AND** enabling verbose output adds exactly one stderr sink

#### Scenario: Framework records are captured
- **WHEN** the HTTP framework emits a standard-library log record
- **THEN** it is written through the shared logger
- **AND** it is not duplicated by an independent handler

### Requirement: Each request is logged once at INFO
The server SHALL write one record per request at `INFO` carrying the method, the matched route template, the status, the duration and the request id. It MUST NOT log request or response bodies, query strings, message text or tool arguments above `DEBUG`.

#### Scenario: Request record
- **WHEN** a request is served
- **THEN** one record names the method, route template, status, duration and request id

#### Scenario: No secrets or content in request records
- **WHEN** a request carries a bearer token or a message body
- **THEN** the request record contains neither the token nor the body text

### Requirement: Turn records identify the session and turn
Server-side turn records at `INFO` SHALL carry the session id and turn id, and the failure reason and error kind when a turn fails. Message, prompt and tool-argument text MUST remain `DEBUG`-only.

#### Scenario: Failed turn is traceable
- **WHEN** a turn fails while served over HTTP
- **THEN** the log names the session id, turn id, failure reason and error kind
- **AND** no prompt text appears at `INFO`
