# Spec Delta

## ADDED Requirements

### Requirement: Backend capability metadata
Backend responses SHALL permit an optional `capabilities` object describing `tool_mode`, `stateful` and `reports_usage`. Its presence SHALL NOT be required of existing implementations or clients.

#### Scenario: Capability discovery
- **WHEN** a backend response includes capabilities
- **THEN** clients can discover its tool mode, statefulness and usage reporting

### Requirement: Additional backend error kinds
The contract SHALL document `rate_limited`, `refused` and `unsupported_language` as additional backend error kinds without changing existing kinds.

#### Scenario: Native backend refusal
- **WHEN** a turn fails with a refusal from its backend
- **THEN** its error kind can be `refused`
