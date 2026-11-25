# Spec Delta

## ADDED Requirements

### Requirement: Conformance covers agent scope

The black-box suite SHALL gate agent scope checks on `agent-scope`. It SHALL verify global defaults, scope validation and omission semantics, and workspace-bound selection when the target reports an active workspace. A suite with multiple workspace contexts sharing agent data SHALL also verify list and session creation eligibility across contexts.

#### Scenario: No active workspace
- **WHEN** the target advertises agent scope and reports a null active workspace
- **THEN** the suite verifies global defaults and rejection of a non-null workspace ID without partial writes

#### Scenario: Active workspace
- **WHEN** the target advertises agent scope and reports an active workspace
- **THEN** the suite verifies bind, list, select, retain, and clear through HTTP under a stable agent ID
- **AND** it verifies that writing a different workspace ID leaves storage intact

#### Scenario: Another workspace can see the same agent data
- **WHEN** the suite can access the same agent records from a different workspace or without a workspace
- **THEN** it verifies that paginated lists exclude out-of-scope agents, direct new session selection fails, and existing sessions still resolve their agent reference
