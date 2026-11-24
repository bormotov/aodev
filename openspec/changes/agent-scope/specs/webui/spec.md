# Spec Delta

## MODIFIED Requirements

### Requirement: Browse and manage agents
On servers advertising `agents`, the Agents screen SHALL list active and archived records with cursor pagination. On servers advertising `agent-scope`, the list SHALL use the active workspace. It SHALL show each record's name, backend, model or backend default, and archive status. Users SHALL be able to create agents and edit active agents through labelled forms for name, backend, model binding, system prompt, and maximum steps.

#### Scenario: Browse multiple pages
- **WHEN** the list spans multiple pages
- **THEN** users can load subsequent pages, including archived records, without duplicating records

#### Scenario: Create an agent
- **WHEN** a user submits valid settings with a configured backend
- **THEN** the saved agent appears in the list and becomes selectable in New chat

#### Scenario: Edit an agent's backend and model
- **WHEN** a user switches backends or switches an explicit model to the backend default
- **THEN** the form offers the backend-default option and the resulting backend's explicit model choices
- **AND** the saved agent reflects the chosen backend and model setting

#### Scenario: Save is rejected
- **WHEN** a save fails because of validation or an active name conflict
- **THEN** the form retains the entered values and displays the API problem so the user can correct them

## ADDED Requirements

### Requirement: Agent settings offer a scope choice

On servers advertising `agent-scope`, Agent settings SHALL offer labelled Global and Workspace choices. Creation SHALL default to Global and editing SHALL display the saved scope. Workspace SHALL be available when there is an active workspace. The form SHALL submit the active workspace ID for Workspace, submit null when changing to Global, and omit scope from unrelated edits.

#### Scenario: Create and reopen a workspace agent
- **WHEN** the user selects Workspace, saves the agent, and reopens its settings
- **THEN** the saved agent is shown with Workspace selected

#### Scenario: Change a workspace agent to global
- **WHEN** the user edits a workspace agent, selects Global, and saves
- **THEN** the saved scope is Global and the agent remains selectable in the active workspace

#### Scenario: Connect without an active workspace
- **WHEN** the server advertises agent scope and reports no active workspace
- **THEN** the scope control offers Global and makes Workspace unavailable

#### Scenario: Connect to an older server
- **WHEN** the server supports agents without advertising agent scope
- **THEN** Agent settings retain their existing behavior and agent writes omit the workspace field

### Requirement: New chat offers only eligible active agents

New chat SHALL use the workspace-eligible agent list and exclude archived agents. A remembered agent SHALL be selectable only when its ID appears among the eligible active agents. When the workspace context changes, Agents and New chat SHALL discard agent results from the previous context and New chat SHALL clear any selection that is no longer eligible.

#### Scenario: Open the agent picker in another workspace
- **WHEN** the user opens New chat in a workspace different from the previously selected agent's workspace
- **THEN** that agent cannot be selected or submitted and global active agents remain available
