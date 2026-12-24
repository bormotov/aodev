# Spec Delta

## ADDED Requirements

### Requirement: Explicit MCP tool failures carry safe diagnostic text
When an MCP tool returns `isError=true`, the runtime SHALL retain the failed tool result and append a safe diagnostic from returned text when available. The added excerpt SHALL be labeled as untrusted tool output, single-line and at most 500 Unicode characters including any truncation marker. Model input, session history and tool result events SHALL convey the same sanitized error.

#### Scenario: A useful cause follows noisy output
- **WHEN** a tool reports repeated warnings followed by `ModuleNotFoundError: No module named 'encodings'` and a stack dump
- **THEN** the diagnostic retains the missing module error and excludes the stack dump
- **AND** the existing tool error marker, authorship and call ID are preserved and the loop can continue

#### Scenario: Mixed sensitive and useful text
- **WHEN** error content contains a safe cause alongside credentials, secret environment values, echoed arguments, private paths and control characters
- **THEN** only the safe cause survives, even when sensitive text spans blocks or the display limit
- **AND** no sensitive fragment is disclosed in the diagnostic to any recipient

#### Scenario: No safe diagnostic
- **WHEN** the result contains only unsafe, unrecognized, malformed, structured or non-text content, or extraction fails
- **THEN** the runtime retains the generic MCP tool error and any applicable connection notice without exposing the payload

#### Scenario: Connection lost after submission
- **WHEN** the transport loses the response after a call is submitted
- **THEN** the runtime preserves the uncertain completion warning without exposing exception details or automatically replaying the call

### Requirement: Operators can correlate MCP tool errors
The server SHALL enrich the single existing MCP tool failure record with the available safe connection ID, tool alias, call ID and sanitized cause when available. The record SHALL follow the server logging limits, exclude raw payloads, prompts, arguments and secrets, and preserve available request, session and turn identifiers.

#### Scenario: One record identifies the failed call
- **WHEN** a tool reports a safe error in a turn with multiple calls
- **THEN** exactly one single-line ERROR for that failure identifies the call, connection, tool, failure kind and safe cause

#### Scenario: Unsafe response still leaves diagnostic metadata
- **WHEN** no text can be safely disclosed
- **THEN** the failure record retains safe identifiers and category without the upstream content
