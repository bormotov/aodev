# Spec Delta

## MODIFIED Requirements

### Requirement: Each setting inherits independently
The server SHALL apply read-only release defaults, optional role overrides, then agent overrides per item. This covers Skills, integrations, individual tools and the four memory permissions, system information, memory event saving, delegation executors and limits, and one access scope. Roles SHALL exclude agent identity, prompt, backend, model and maximum steps.

#### Scenario: Pin a matching value
- **WHEN** an operator explicitly saves a value equal to the inherited value and the parent later changes
- **THEN** the saved value persists until reset, including explicit false

#### Scenario: New catalog entry
- **WHEN** an item appears after a bulk operation or a release changes a default
- **THEN** every layer without an explicit choice for that item inherits the new value

### Requirement: Defaults follow the existing creation experience
The server SHALL select built-in and system Skills plus workspace and project Skills for the applicable workspace binding, all catalog integrations, all four memory permissions (read, add, update, delete) and system information by default when supported. Delegation SHALL start with no executors, three concurrent assignments and depth two. Existing runtime feature gates SHALL remain authoritative.

#### Scenario: Selected but unavailable integration
- **WHEN** an integration has no usable credentials
- **THEN** its default selection remains on and its tools are unavailable

#### Scenario: Override read as a group
- **WHEN** a role disables read and an agent resets its read override
- **THEN** the agent inherits that denial for list, search and direct read while its write permissions resolve independently
