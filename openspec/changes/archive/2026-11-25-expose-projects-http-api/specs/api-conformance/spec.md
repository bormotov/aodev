# API Conformance Spec Delta

## ADDED Requirements

### Requirement: Conformance covers project management and membership

The HTTP-only suite SHALL gate project management and membership checks on `projects`, use the advertised active workspace, and validate success and Problem responses against the contract. The suite SHALL use a documented workspace fixture for directory checks.

#### Scenario: Project lifecycle and rejected writes

- **WHEN** the suite creates, reads, paginates, updates and deletes projects
- **THEN** it verifies workspace ownership, stable IDs, Location, name conflicts and bearer protection when configured
- **AND** it verifies strict inputs, unknown and mismatched IDs, directory validation and unchanged state after a rejected write

#### Scenario: Session membership and deletion conflict

- **WHEN** the suite creates projectless and project sessions with inline settings and with an agent reference where available
- **THEN** it verifies membership on create, read, patch and list, including combined filters and pagination
- **AND** it checks that a project with sessions cannot be deleted and can be deleted after those sessions are removed

### Requirement: Conformance covers the contextual Skill catalog

The HTTP-only suite SHALL gate catalog checks on `project-skill-catalog` and use a documented workspace fixture with workspace and project definitions. It SHALL validate origin metadata, qualified references, context selection and page boundaries against the contract.

#### Scenario: Scoped paginated listing

- **WHEN** the suite lists Skills with project, agent and combined selectors
- **THEN** it verifies the expected global, workspace and project entries without unrelated project definitions or duplicate pages
- **AND** a project name or directory update affects the next catalog read and an available reference can be attached

#### Scenario: Invalid selectors and protected operations

- **WHEN** the suite submits malformed or unknown selectors, or lacks credentials on a protected deployment
- **THEN** it receives the documented Problem response and bearer challenge where applicable
