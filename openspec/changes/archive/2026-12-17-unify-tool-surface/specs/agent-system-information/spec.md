# Spec Delta

## MODIFIED Requirements

### Requirement: Discoverable system coverage
`system_describe`, `system_list` and `system_get` SHALL share one kind catalog, and `system_describe` SHALL catalog every system area and identify its inspection route, dedicated tools, supported proposals or reason for exclusion. For each cataloged kind it SHALL identify the operations that kind supports. For visible settings it SHALL describe types, constraints, defaults, source, controls, scope and restart behavior. The read suite SHALL expose safe current and staged values separately where available, subject to existing scope, pagination and text protections.

#### Scenario: Explore available areas
- **WHEN** a reader explores the catalog
- **THEN** it covers server information and inventory, configuration sources, agents, roles, defaults, delegation, tools, Skills and installation, integrations, backends and models, workspaces, projects, boards, OpenSpec, sessions, memory and plan review
- **AND** it distinguishes unavailable features, dedicated operations and human-only data without returning secrets, logs, transcripts, memory entries or reviewer-only plans

#### Scenario: A kind is not supported by an operation
- **WHEN** a reader asks for a kind through an operation the catalog does not give it
- **THEN** the catalog entry and the tool error both identify the operation that supports it

### Requirement: Verify catalog completeness
Automated checks SHALL compare the catalog with HTTP operations, resource and settings schemas, configuration definitions, capabilities and registered tools. Every entry SHALL have an explicit inspection and proposal policy or a documented exclusion. Unknown fields SHALL remain hidden. Built-in guides SHALL cover inheritance, diagnostics and human review.

#### Scenario: A new setting is added
- **WHEN** a setting lacks a policy or a guide references a missing entry
- **THEN** verification fails naming the offending entry

#### Scenario: A tool kind drifts from the catalog
- **WHEN** a registered tool advertises a kind the catalog does not define, or a catalog kind with that operation is missing from the tool
- **THEN** verification fails naming the kind and the tool
