# Logging Spec Delta

## ADDED Requirements

### Requirement: Server failures produce one error record

Once logging is configured, the Python HTTP server SHALL write exactly one `ERROR` record per failed operation or exception that represents a failure, including handled failures and errors reported by external calls without an exception. Each record SHALL occupy one physical log line and identify the component, operation and safe failure category, with relevant correlation IDs when available. Existing log-level filtering applies.

#### Scenario: Storage exception crosses several layers

- **WHEN** a session or memory database operation fails and its exception is wrapped and handled by the server
- **THEN** the log contains exactly one single-line `ERROR` for that failure with the failing operation, exception class or error kind, and available request or turn identifiers
- **AND** the existing HTTP or turn failure behavior is preserved

#### Scenario: A failed dependency call is recovered

- **WHEN** an external call fails and the server uses its existing retry or fallback path
- **THEN** the log contains one `ERROR` per distinct failed attempt, including attempts after which the parent operation succeeds
- **AND** subsequent handlers do not duplicate records for the same failure

#### Scenario: Failure outside an HTTP request

- **WHEN** a failure occurs during startup after logging is configured, background processing or shutdown
- **THEN** the log contains one single-line `ERROR` identifying the failed operation even if no request or turn ID is available

#### Scenario: Normal completion or cancellation

- **WHEN** normal control flow uses an exception for iteration termination or requested cancellation
- **THEN** that signal produces no failure record

### Requirement: External failure diagnostics accompany server errors

The server SHALL include available safe diagnostics from the external system on the same `ERROR` line as the failure. It SHALL bound diagnostic text, normalize line breaks and control characters, and redact secrets and sensitive content. When the diagnostic is unavailable or unsafe to extract, the server SHALL log the available safe failure metadata.

#### Scenario: Any backend handles a failure

- **WHEN** any backend handles a failed operation, such as generation, streaming, model loading, a catalog call or a readiness check
- **THEN** one `ERROR` line identifies the backend, operation and failure category using the common reporting convention
- **AND** it retains available safe service diagnostics, such as an HTTP status, provider error code, type and message, or native SDK error details
- **AND** the resulting chat message, HTTP response or backend outcome follows its existing behavior

#### Scenario: Unsafe or malformed diagnostics

- **WHEN** a failure response is malformed, or its diagnostic contains a credential, echoed input or a line break
- **THEN** the error record contains safe failure metadata and any safe portion of the diagnostic on one line
- **AND** resolved secrets, message content, prompts, tool arguments and raw payloads do not appear in the error record
- **AND** diagnostic extraction does not replace or suppress the original failure

## MODIFIED Requirements

### Requirement: Normal log levels never contain prompt or tool content

Records at `INFO` and above MUST carry only identifiers, counts, step numbers, durations and outcomes, with sanitized configuration option values permitted in configuration change records and safe failure diagnostics permitted in server `ERROR` records. Message content, prompts and tool arguments MUST appear only at `DEBUG` level.

#### Scenario: Prompt text stays out of info records

- **WHEN** a turn runs with a distinctive prompt at `INFO` level
- **THEN** the log file does not contain that prompt text
- **AND** it contains the session identifier and turn outcome instead

### Requirement: Native backend diagnostics omit content

Apple backend errors in the HTTP server SHALL be logged once at `ERROR` with SDK error class and status when available. Outside the HTTP server the existing `WARNING` level applies. Message content SHALL be DEBUG-only. Session reuse or rebuild and its reason SHALL be logged at INFO without content.

#### Scenario: SDK failure

- **WHEN** an SDK error occurs
- **THEN** the server error record or standalone CLI warning identifies its class and available status without prompt, response or tool content
