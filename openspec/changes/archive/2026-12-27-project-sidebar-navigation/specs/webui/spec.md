## ADDED Requirements

### Requirement: Move a session from its sidebar menu

On connections advertising `session-project-move` and `projects`, the sidebar session menu SHALL offer Move to before Delete and after Rename when present. Its keyboard and touch accessible submenu SHALL list all active-workspace projects in sidebar order followed by No project. The current destination SHALL be marked and inert. There SHALL be no create action or drag and drop.

#### Scenario: Choose a destination

- **WHEN** a user opens Move to for a session without a project
- **THEN** No project is marked and projects without sessions are available, including those beyond the first page
- **AND** choosing a project submits only its ID as project_id for that session

#### Scenario: Remove membership

- **WHEN** the user selects No project on a project session
- **THEN** the UI submits an explicit null project_id

#### Scenario: Changed membership

- **WHEN** the server confirms a move
- **THEN** the sidebar reflects the returned membership once and the active conversation stays open
- **AND** for a moved active session the destination expands, the project indicator updates and project-specific panels and subscriptions follow the new membership

#### Scenario: Failed request

- **WHEN** a move fails
- **THEN** the UI reports the error without applying the requested membership, refreshes stale choices and permits retry

#### Scenario: Older connection

- **WHEN** move support is absent
- **THEN** Move to is absent, existing menu actions remain available and no membership patch is sent
