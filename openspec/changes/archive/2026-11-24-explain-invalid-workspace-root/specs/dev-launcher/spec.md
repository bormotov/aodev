# Spec Delta

## ADDED Requirements

### Requirement: Unexpected child exits include their diagnostic output
When a child exits before the launcher is ready, the launcher error SHALL include the child's recent output needed to explain the failure, without requiring the operator to locate earlier prefixed lines.

#### Scenario: API rejects stale workspace configuration
- **WHEN** the API exits during startup because its configured workspace directory is missing
- **THEN** the launcher reports the API exit and includes the workspace configuration error with its configured path and recovery guidance

#### Scenario: Child exits without diagnostic output
- **WHEN** a child exits before readiness without writing diagnostic output
- **THEN** the launcher reports which child exited and its exit status without referring to earlier output
