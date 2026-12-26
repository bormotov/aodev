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

### Requirement: Operators configure a separate tool call timeout
The v1 MCP connection API and WebUI SHALL expose `call_timeout_seconds` as an integer from 1 through 86400 for stdio and Streamable HTTP. It SHALL default to 330 for existing connections on upgrade and new connections on omission. Changes SHALL persist independently of `idle_timeout_seconds`.

#### Scenario: Upgrade or create without an explicit limit
- **WHEN** an operator reads an upgraded connection or creates one without the field
- **THEN** list and detail responses and the editor show 330 seconds and preserve the independent idle setting

#### Scenario: Edit and restart
- **WHEN** an operator sets 90 seconds on one connection, patches another field and restarts
- **THEN** the first connection still uses 90 and other connections retain their limits

#### Scenario: Invalid input
- **WHEN** a create or patch supplies null, a boolean, a string, a fractional value or an out-of-range number
- **THEN** the server returns a validation error without committing any part of the request

### Requirement: Execution honors one deadline
The runtime SHALL apply the selected connection's execution limit from tool submission through response across both transports. Setup, discovery, authorization and idle cleanup SHALL retain independent limits. Changing the setting SHALL affect subsequent calls without interrupting an active call.

#### Scenario: Long quiet operation
- **WHEN** a submitted tool returns successfully after 45 seconds of silence under the default limit
- **THEN** the caller receives its result even if the idle interval is shorter than the call

#### Scenario: Deadline expires after submission
- **WHEN** a submitted call exceeds its configured limit, even with progress messages
- **THEN** the caller receives the applicable duration, an aodev timeout and an uncertain completion warning
- **AND** aodev discards the affected connection without replaying the call and records one correlated error

### Requirement: Distinguish upstream Blender failures
For recognized explicit MCP tool errors the server SHALL distinguish an unreachable Blender bridge, an upstream bridge timeout and a Blender CLI timeout using bounded safe causes. It SHALL preserve existing diagnostic protections and distinguish these from an aodev deadline. Timeouts SHALL warn that side effects may already have occurred and MUST NOT trigger automatic replay.

#### Scenario: Bridge unavailable
- **WHEN** tool error text contains "Cannot connect to Blender at localhost:9876" followed by private details
- **THEN** the agent, history, returned event and single correlated log record identify bridge unavailability without exposing address, private text or credentials

#### Scenario: Upstream deadline wins
- **WHEN** the server reports "Blender CLI timed out after 120s" or "Blender connection timed out at localhost:9876" before the configured deadline
- **THEN** the safe cause identifies CLI or bridge timeout and does not attribute it to the aodev deadline

### Requirement: Blender MCP turns offer verified modeling guidance
The server SHALL ship an on-demand built-in `using-blender` Skill and automatically offer it when a callable MCP tool has the original name `execute_blender_code` or `execute_blender_code_for_cli`. It SHALL respect existing Skill precedence, exclusions and configured roots. The guide SHALL require inspecting actual geometry before reporting modeling success and reopening and inspecting requested saved deliverables.

#### Scenario: Guide follows tool availability
- **WHEN** a tool-capable turn exposes either execution tool under a generated alias
- **THEN** the built-in guide is available once without a saved attachment if installed, allowed and not shadowed
- **AND** a turn with neither tool gets no automatic offer

#### Scenario: Choose an execution mode
- **WHEN** the agent loads the guide
- **THEN** it describes bridge checks, interactive and background startup, CLI operation on a saved file, explicit saves and conditions for authorized shell use
- **AND** it instructs the agent to inspect state before considering a retry after uncertain completion

#### Scenario: A saved mesh has the wrong topology
- **WHEN** a truncated icosahedron was requested but inspection finds 1280 triangles
- **THEN** the guide requires rejecting the result, checking expected counts and face sizes, and correcting and rechecking or reporting the discrepancy
- **AND** a successful exit or save alone cannot establish correctness and unavailable inspection must be disclosed
