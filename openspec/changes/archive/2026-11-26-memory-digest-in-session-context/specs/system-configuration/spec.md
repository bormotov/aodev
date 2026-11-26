# Spec Delta

## ADDED Requirements

### Requirement: The memory digest budget is a managed startup option

Regular Python runtimes SHALL accept `memory.digest_budget_bytes` as a nonnegative integer, defaulting to 2048 bytes. `AODEV_MEMORY_DIGEST_BUDGET_BYTES` SHALL override file layers. The server SHALL expose the effective value and its source. Managed PATCH SHALL accept the same values or null for removal and follow existing revision, pending-value, and restart rules.

#### Scenario: Stage a disabled digest

- **WHEN** a client stages a budget of zero with the current managed revision
- **THEN** the running server reports the pending value through the existing configuration interface
- **AND** zero disables the digest after restart if it is the effective value

#### Scenario: Environment precedence and removal

- **WHEN** an environment value overrides a file value
- **THEN** the effective configuration reports the environment value and source
- **AND** removing the managed value preserves the normal precedence of other layers

#### Scenario: Reject invalid budgets

- **WHEN** a negative, fractional, or boolean budget is supplied in a startup file or managed PATCH
- **THEN** startup fails validation or PATCH returns `400 validation_error`, respectively
- **AND** a rejected PATCH leaves the managed file and its backups intact
