## ADDED Requirements

### Requirement: Discoverable system coverage
`system_describe` SHALL catalog every system area and identify its inspection route, dedicated tools, supported proposals or reason for exclusion. For visible settings it SHALL describe types, constraints, defaults, source, controls, scope and restart behavior. The read suite SHALL expose safe current and staged values separately where available, subject to existing scope, pagination and text protections.

#### Scenario: Explore available areas
- **WHEN** a reader explores the catalog
- **THEN** it covers server information and inventory, configuration sources, agents, roles, defaults, delegation, tools, Skills and installation, integrations, backends and models, workspaces, projects, boards, OpenSpec, sessions, memory and plan review
- **AND** it distinguishes unavailable features, dedicated operations and human-only data without returning secrets, logs, transcripts, memory entries or reviewer-only plans

### Requirement: Inspect role inheritance
`system_list` and `system_get` SHALL support roles including archived roles on request. Readers SHALL be able to retrieve release defaults, explicit role settings, visible assignments and each visible agent's role, individual overrides, effective values and winning source per item, including access scope and delegation limits.

#### Scenario: Diagnose a disabled tool
- **WHEN** a role enables a tool and an assigned agent pins false
- **THEN** the agent detail shows both choices, the effective denial and what resetting the pin would inherit
- **AND** role references, nested choices, counts and cursors reveal no foreign assignments

### Requirement: Explain the current turn
`system_self` SHALL use the current turn context to report agent, role, session, workspace, project, actual backend and known model, limits, active Skills, integrations, delegation, read and propose permissions and callable tools. It SHALL distinguish configured selections from runtime availability and explain unavailable visible items safely.

#### Scenario: Runtime restricts a selection
- **WHEN** a selected integration lacks credentials and the turn overrides the default backend
- **THEN** the result reports the actual backend, marks any unresolved model unknown and explains the unavailable tools without credential references

### Requirement: Verify catalog completeness
Automated checks SHALL compare the catalog with HTTP operations, resource and settings schemas, configuration definitions, capabilities and registered tools. Every entry SHALL have an explicit inspection and proposal policy or a documented exclusion. Unknown fields SHALL remain hidden. Built-in guides SHALL cover inheritance, diagnostics and human review.

#### Scenario: A new setting is added
- **WHEN** a setting lacks a policy or a guide references a missing entry
- **THEN** verification fails naming the offending entry
