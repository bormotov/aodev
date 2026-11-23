# Spec Delta

## MODIFIED Requirements

### Requirement: Conformance covers Agent lifecycle and session references

The black-box suite SHALL gate Agent lifecycle and reference creation checks on the `agents` capability, validate Agent and session responses against the contract, and retain inline session coverage for all implementations supporting sessions.

#### Scenario: Agent lifecycle over HTTP

- **WHEN** the implementation advertises `agents`
- **THEN** the suite covers create with `Location`, read, paginated list, update, and idempotent archive
- **AND** it verifies stable IDs, readable archived records, and bearer protection when configured

#### Scenario: Session read reflects current agent configuration

- **WHEN** the suite creates a session, edits the referenced agent, and reads the existing session
- **THEN** it verifies the same agent reference and the updated configuration in the session response
- **AND** it verifies listing by agent ID and continued use of existing sessions

#### Scenario: Inline compatibility

- **WHEN** the suite creates a session through deprecated inline configuration
- **THEN** it verifies creation succeeds and the session subsequently reports the resolved persisted agent configuration

#### Scenario: Agent and session write failures

- **WHEN** writes use invalid fields, duplicate names, unknown or archived IDs, or mixed session creation modes
- **THEN** the suite verifies the documented status, Problem code, and absence of partial writes

#### Scenario: Default maximum steps

- **WHEN** the suite creates an Agent without `max_steps`
- **THEN** the response reports a value of 100

### Requirement: Conformance covers backend model catalogs

The conformance suite SHALL gate model catalog checks on `backend-model-catalog` and exercise the HTTP contract using a deterministic backend fixture. The fixture SHALL provide multiple identifiers and support a controlled catalog change without requiring installed models.

#### Scenario: Read a catalog after a provider change

- **WHEN** the suite reads a participating backend's catalog, changes the fixture's catalog and reads it again
- **THEN** each response validates against OpenAPI and the second response reflects the change

#### Scenario: Bind a model from a catalog

- **WHEN** the suite creates an Agent with a listed identifier and creates a session referencing that Agent
- **THEN** the Agent and session report the selected identifier
- **AND** an Agent write with a nondefault identifier missing from the catalog is rejected

#### Scenario: Check access and unsupported IDs

- **WHEN** the suite invokes discovery without valid credentials on an authenticated server, or invokes it with valid credentials for an unknown or unsupported backend
- **THEN** the response validates against the corresponding OpenAPI problem shape and code

### Requirement: Conformance covers Skill management and captured attachments

The HTTP-only suite SHALL gate Skill checks on the skills capability and validate responses against shared schemas. It SHALL cover CRUD, cursor pagination, strict input, bearer protection, duplicate names, attachment conflicts, and current Skill resolution in existing sessions. It SHALL verify storage remains intact after rejected writes.

#### Scenario: Lifecycle and name normalization

- **WHEN** an implementation advertises skills
- **THEN** the suite covers create with Location, read, update, paginated list, delete, and unknown IDs
- **AND** duplicate name checks include tabs, line breaks, nonbreaking spaces, and distinct case and internal whitespace

#### Scenario: Existing sessions resolve Skill edits and detachment

- **WHEN** the suite attaches Skills to an Agent, creates a session, then edits or detaches a Skill and reads or continues the session
- **THEN** Agent responses show the current IDs and session responses show the current Skill values
- **AND** a later turn uses the edited attachment set
- **AND** deleting a detached Skill does not remove session history

#### Scenario: Invalid and conflicting writes

- **WHEN** the suite sends unknown fields, null required values, duplicate attachment IDs, unknown Skill references, or deletion of attached Skills
- **THEN** it verifies the documented problem status and code and absence of partial writes
- **AND** an archived Agent's retained attachment also prevents deletion

#### Scenario: Protected operations

- **WHEN** authentication is enabled and the suite calls Skill operations without valid credentials
- **THEN** it receives the existing unauthorized problem and bearer challenge
