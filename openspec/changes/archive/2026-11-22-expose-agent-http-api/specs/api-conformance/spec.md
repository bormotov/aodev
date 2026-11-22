# Spec Delta

## ADDED Requirements

### Requirement: Conformance covers Agent lifecycle and session references

The black-box suite SHALL gate Agent lifecycle and reference creation checks on the `agents` capability, validate Agent and session responses against the contract, and retain inline session coverage for all implementations supporting sessions.

#### Scenario: Agent lifecycle over HTTP
- **WHEN** the implementation advertises `agents`
- **THEN** the suite covers create with `Location`, read, paginated list, update, and idempotent archive
- **AND** it verifies stable IDs, readable archived records, and bearer protection when configured

#### Scenario: Session immutability and inline compatibility
- **WHEN** the suite creates sessions around an agent edit and subsequent archive
- **THEN** it verifies the reference, each captured snapshot, listing by agent ID, and continued use of existing sessions
- **AND** it verifies that deprecated inline creation still succeeds, including after the inline agent is archived

#### Scenario: Agent and session write failures
- **WHEN** writes use invalid fields, duplicate names, unknown or archived IDs, or mixed session creation modes
- **THEN** the suite verifies the documented status, Problem code, and absence of partial writes
