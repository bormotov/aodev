# Spec Delta

## ADDED Requirements

### Requirement: Settings show direct relationships as read-only lists
Each nonempty incoming relationship on a saved resource SHALL have a descriptive heading with the complete count and an expanded list of all visible related names or session titles, once per object. Empty groups SHALL be omitted. The lists SHALL contain no links, disclosure controls or editing actions. Archived or explicitly unavailable entries SHALL have a leading gray dot with an accessible status label. Active entries SHALL have no dot.

#### Scenario: Results span pages
- **WHEN** seven agents reference a backend across two pages and one is archived
- **THEN** the heading counts seven and all seven names appear without interaction
- **AND** only the archived agent has a gray dot labelled as archived

#### Scenario: No related objects
- **WHEN** the selected object has no references of a given kind
- **THEN** that group has no heading or placeholder

### Requirement: Agent selections appear on the selected resources
Agent, backend and integration settings SHALL list agents that currently select the resource as an executor, backend or integration respectively. The lists SHALL reflect saved selections regardless of actual use. The existing affected-chat summary SHALL retain its current behavior.

#### Scenario: Configured delegation
- **WHEN** A selects B as an executor, B explicitly selects itself and C previously delegated to B but removed the selection
- **THEN** B lists A and B as parents and omits C

#### Scenario: Backend and integration selections
- **WHEN** A and B select the same backend and only B selects an integration awaiting credentials
- **THEN** the backend lists both agents
- **AND** the integration lists only B

### Requirement: Managed Skill settings distinguish direct attachments
Managed Skill settings SHALL show separate groups for agents directly attaching the Skill and integrations referencing it. An agent receiving a Skill solely through an integration SHALL be excluded from the agent group.

#### Scenario: Shared Skill
- **WHEN** A attaches a Skill directly, integration I references it and B only selects I
- **THEN** the Skill lists A under agents and I under integrations
- **AND** B is absent

### Requirement: Project settings show direct membership
Project settings SHALL list all sessions currently assigned to that project and all catalog Skills scoped to that project in separate groups. Session activity and shared workspace membership SHALL NOT determine inclusion.

#### Scenario: Project with older sessions
- **WHEN** a project has an inactive session, a recent session and a project Skill
- **THEN** both titles appear under sessions and the project Skill appears under Skills
- **AND** other projects' members, workspace Skills and agents inferred from sessions are absent

### Requirement: Relationship reads respect availability
The WebUI SHALL request only supported relationships and keep settings usable when a read fails. Failed reads SHALL be distinguishable from empty results. Switching objects SHALL clear unrelated results.

#### Scenario: Partial failure
- **WHEN** a project's session request fails and its Skill catalog loads
- **THEN** the UI indicates the session read failure, displays any matching Skills and allows editing

#### Scenario: Unsupported relationship
- **WHEN** the server lacks delegation support
- **THEN** the agent editor omits the parent group and performs no delegation-specific read
