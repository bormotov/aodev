## MODIFIED Requirements

### Requirement: Defaults follow the existing creation experience
The server SHALL select built-in and system Skills plus workspace and project Skills for the applicable workspace binding, all native integrations, all four memory permissions (read, add, update, delete) and system information by default when supported. Delegation SHALL start with no executors, three concurrent assignments and depth two. MCP integrations SHALL default to off. Existing runtime feature gates SHALL remain authoritative.

#### Scenario: Selected but unavailable integration
- **WHEN** a native integration has no usable credentials
- **THEN** its default selection remains on and its tools are unavailable

#### Scenario: Override read as a group
- **WHEN** a role disables read and an agent resets its read override
- **THEN** the agent inherits that denial for list, search and direct read while its write permissions resolve independently

#### Scenario: Inherit an explicit MCP grant
- **WHEN** a role enables an MCP connection and an agent disables it
- **THEN** that agent loses access until reset restores the role grant
- **AND** another connection added later remains off at both layers
