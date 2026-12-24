# mcp-integrations Specification

## Purpose

Let agents use tools published by local applications and remote services through configurable MCP connections.

## Requirements

### Requirement: Operators control MCP enablement
The regular authenticated server SHALL enable operator-managed MCP connections by default and expose `[server] mcp_enabled` as an editable System configuration option in the WebUI. The managed setting and its environment override (`AODEV_MCP_ENABLED`) SHALL take effect after restart, while conformance servers SHALL keep MCP disabled unless explicitly configured for the MCP profile.

#### Scenario: MCP is enabled by default
- **WHEN** an authenticated regular server starts without an explicit MCP setting
- **THEN** it advertises `mcp-integrations` and exposes the enabled `server.mcp_enabled` option in System configuration

#### Scenario: Operator disables MCP
- **WHEN** an operator disables `mcp_enabled` in **System → Server** or sets `AODEV_MCP_ENABLED=0` and restarts
- **THEN** the server stops advertising `mcp-integrations` and does not expose MCP routes or agent MCP selections

### Requirement: Operators manage MCP connections
Servers advertising `mcp-integrations` SHALL provide authenticated v1 operations to create, list, inspect, edit, test, refresh and remove MCP connections with opaque stable IDs, names, transport settings, idle timeout, optional managed Skill and diagnostic status. Settings SHALL survive restart. Only trusted operators may configure or test executable commands.

#### Scenario: Configure a local application
- **WHEN** an operator saves a stdio executable, arguments and explicit environment values
- **THEN** the server stores them without launching a process and later runs the executable directly with those arguments

#### Scenario: Protect existing selections
- **WHEN** removal would break a saved role or agent reference including an exclusion or archived record
- **THEN** removal fails with a conflict and leaves the connection intact

#### Scenario: Invalid update
- **WHEN** a patch mixes HTTP and stdio settings or contains an invalid Skill reference
- **THEN** the entire edit fails without changing the prior settings, credentials or Skill

### Requirement: Remote authorization
Streamable HTTP SHALL support anonymous access, Bearer tokens, API key headers and OAuth 2.1 with discovery, dynamic client registration, PKCE, refresh when available and disconnect. Credentials and secret environment values SHALL be protected at rest and excluded from settings reads, exports, logs, events and model input.

#### Scenario: Complete browser authorization
- **WHEN** the operator connects and completes the matching authorization flow
- **THEN** the connection can discover tools using the grant and reports authorization status without revealing tokens

#### Scenario: Reject an unrelated callback
- **WHEN** an OAuth callback has invalid, expired or reused state
- **THEN** authorization fails and existing grants remain unchanged

#### Scenario: Change destination or disconnect
- **WHEN** the operator changes the destination origin or disconnects authorization
- **THEN** previous credentials and authenticated sessions cannot be reused and protected tools require fresh authorization

### Requirement: Inspect the entire tool catalog
An operator SHALL be able to test a connection and refresh all pages of advertised tools. The WebUI SHALL show transport-specific settings, authorization actions, connection status and a searchable list of names, descriptions and input schemas without individual enable switches. Probes SHALL release their resources independently of agent sessions.

#### Scenario: Discover a paginated catalog
- **WHEN** a server returns more than one page
- **THEN** the operator can inspect every advertised tool and an eligible agent receives the complete catalog without a tool count limit

#### Scenario: Discovery fails
- **WHEN** a later page fails or a cursor repeats
- **THEN** the operator sees a sanitized failure and the partial catalog never replaces a complete snapshot

### Requirement: Reuse a session connection
The runtime SHALL acquire a connection lazily for each session and integration pair, share it across turns, and close it after the configured idle interval, session termination or server shutdown. Idle cleanup SHALL spare in-flight calls. Reconnection SHALL signal possible loss of unsaved application state.

#### Scenario: Concurrent first use and reuse
- **WHEN** two calls first need the same connection and another turn uses it before expiry
- **THEN** one connection serves them and a different session obtains its own connection

#### Scenario: Idle timeout
- **WHEN** an invocation exceeds the idle interval and then completes
- **THEN** idle timing starts after completion and the next use after expiry opens a fresh connection with a state-loss notice

#### Scenario: End a session
- **WHEN** one of two sessions ends
- **THEN** its connections and owned subprocesses are released and the other session remains usable

### Requirement: Invoke tools through ordinary agent turns
The runtime SHALL expose tools with stable collision-free names and original input schemas, route calls to the selected connection and record normal integration authorship. It SHALL propagate bounded text and structured results, label unsupported media by type, and report sanitized errors without replaying uncertain operations.

#### Scenario: Two connections publish the same name
- **WHEN** an agent selects both connections alongside native tools
- **THEN** each tool is separately addressable and recorded with its connection and original operation identity

#### Scenario: Mixed output
- **WHEN** a tool returns text, JSON and an image
- **THEN** history and model input contain the text, structured data and an image placeholder without encoded image bytes

#### Scenario: Interrupted modification
- **WHEN** a call loses its connection after submission or times out
- **THEN** the agent receives an error indicating uncertain completion and no automatic second submission occurs

#### Scenario: Catalog changes while a turn runs
- **WHEN** a tool disappears or its schema changes after the turn captured its catalog
- **THEN** the stale invocation fails safely and the next turn can use the refreshed catalog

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
