# Spec Delta

## ADDED Requirements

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
