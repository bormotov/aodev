# Spec Delta

## MODIFIED Requirements

### Requirement: Choose an optional project for a new chat

On servers advertising `projects` with an active workspace, New chat SHALL offer an optional project picker that provides access to all project pages. It SHALL default to No project unless the route supplies a project, in which case that project SHALL be selected. A route-supplied project SHALL be resolved across project pages. A project loading failure SHALL allow retry and a projectless submission. A selection from a previous workspace SHALL be cleared on workspace change, and an unresolvable route-supplied project SHALL fall back to No project.

#### Scenario: Create a chat in a project

- **WHEN** the user selects an active agent and a project from the active workspace and submits
- **THEN** the request includes the selected `agent_id` and `project_id`
- **AND** the UI opens the returned session

#### Scenario: Create a projectless chat

- **WHEN** the user submits with No project or the server lacks project support
- **THEN** the request omits `project_id`

#### Scenario: Project is deleted before submission

- **WHEN** session creation returns `project_not_found`
- **THEN** New chat shows the failure, refreshes the project choices, and clears the rejected selection while retaining the chosen agent

#### Scenario: Open New chat from a project heading

- **WHEN** the user activates the plus action beside a project in the session sidebar
- **THEN** the same New chat form opens with the project picker set to that project
- **AND** the agent picker and other form controls follow their existing behavior

#### Scenario: Reload a preselected project

- **WHEN** the user reloads the New chat route that names a project in the active workspace
- **THEN** the project picker still selects that project
- **AND** submitting includes its `project_id`

#### Scenario: Preselected project is on a later project page

- **WHEN** the route names a project that is not on the first project page
- **THEN** New chat loads further project pages until it resolves that project
- **AND** the picker selects it

#### Scenario: Preselected project is unavailable

- **WHEN** the route names a project that is absent from the active workspace after all project pages load
- **THEN** New chat clears the preselection and shows No project
- **AND** the form remains usable without sending that `project_id`
