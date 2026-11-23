# Spec Delta

## ADDED Requirements

### Requirement: Conformance covers Skill management and captured attachments

The HTTP-only suite SHALL gate Skill checks on the skills capability and validate responses against shared schemas. It SHALL cover CRUD, cursor pagination, strict input, bearer protection, duplicate names, attachment conflicts, and session captures. It SHALL verify storage remains intact after rejected writes.

#### Scenario: Lifecycle and name normalization
- **WHEN** an implementation advertises skills
- **THEN** the suite covers create with Location, read, update, paginated list, delete, and unknown IDs
- **AND** duplicate name checks include tabs, line breaks, nonbreaking spaces, and distinct case and internal whitespace

#### Scenario: Attachments and snapshots
- **WHEN** the suite attaches skills to agents and creates sessions before and after skill edits and detachment
- **THEN** Agent responses show the current IDs and session responses show complete immutable captured values
- **AND** deleting a detached Skill preserves earlier captures

#### Scenario: Invalid and conflicting writes
- **WHEN** the suite sends unknown fields, null required values, duplicate attachment IDs, unknown skill references, or deletion of attached skills
- **THEN** it verifies the documented problem status and code and absence of partial writes
- **AND** an archived agent's retained attachment also prevents deletion

#### Scenario: Protected operations
- **WHEN** authentication is enabled and the suite calls Skill operations without valid credentials
- **THEN** it receives the existing unauthorized problem and bearer challenge
