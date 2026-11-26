# Spec Delta

## MODIFIED Requirements

### Requirement: Agent forms manage Skill attachments

On servers advertising skills, Agent create/edit forms SHALL offer labelled multiple selection with Skill names and descriptions and access to all list pages. With `skill-references`, the selection SHALL use qualified references from the managed list and supported Skill catalogs, show scope for namesakes, and submit `skill_refs`. With only the legacy capability, it SHALL use managed IDs and `skill_ids`. Selections SHALL initialize from saved attachments and preserve retained order across pagination and retries. Editing SHALL send attachments only when the selection changes.

#### Scenario: Select across pages
- **WHEN** a user selects managed and disk Skills from different pages on a qualified server and saves a new agent
- **THEN** every selected reference is submitted once in selection order

#### Scenario: Detach all
- **WHEN** a user clears all existing attachments and saves an active agent
- **THEN** the patch sends an empty attachment array in the field supported by the server

#### Scenario: Preserve attachments during unrelated edits
- **WHEN** a user edits other agent settings while Skill pages are loading, unavailable, or only partly loaded
- **THEN** the patch omits attachment fields and existing attachments remain intact

#### Scenario: A selected Skill disappears
- **WHEN** refresh or saving reports that a selected Skill is missing
- **THEN** the form retains the selection and other draft values, shows the failure, and supports refresh and explicit removal of the unavailable reference

#### Scenario: Archived agents
- **WHEN** an archived agent appears in Agents
- **THEN** its existing read-only behavior applies to Skill attachments as well

#### Scenario: Select among same-name definitions
- **WHEN** an eligible managed, workspace, and project definition share a name
- **THEN** the picker labels their scopes and permits selecting their distinct paths

#### Scenario: Attach a Skill from a registered project

- **WHEN** an eligible Skill from a registered project is available through the contextual catalog
- **THEN** the picker shows its project name and offers its qualified reference
- **AND** the picker shows one option per reference when multiple catalogs return that reference

#### Scenario: Project Skill eligibility follows the agent scope

- **WHEN** an agent is scoped to the active workspace
- **THEN** the picker offers project Skills from that workspace and follows the existing workspace eligibility rules for other disk Skills
- **AND** a global agent can also select eligible project Skills from the active workspace

#### Scenario: Attach and reopen a built-in Skill

- **WHEN** a supporting server offers a built-in Skill to a global or workspace-bound agent
- **THEN** the picker shows its name, description, and Built-in origin, including when there is a same-name user Skill
- **AND** saving and reopening the agent preserves the selection and displays its origin

### Requirement: Show Skill origins in the Skills browser

The Skills page SHALL identify managed Skills as Global and label disk definitions with their Built-in, Workspace, or Project origin and applicable scope. With `project-skill-catalog`, it SHALL show registered project Skills with the current project name. Project Skill browsing SHALL support pagination and retry independently of managed Skill editing.

#### Scenario: Same-name Skills have different origins

- **WHEN** a managed Skill and disk Skills from a workspace and two registered projects share a name
- **THEN** the page identifies the managed definition as Global, the workspace definition as Workspace, and each project definition by its own project name
- **AND** the registered project Skill entries are read-only

#### Scenario: The project directory changes

- **WHEN** a project is renamed, its directory changes, or it is deleted and the project catalog refreshes
- **THEN** the registered project Skill list reflects the refreshed catalog

#### Scenario: An older server only offers disk Skill metadata

- **WHEN** a server supplies `disk-skills` without the contextual catalog
- **THEN** disk entries continue to show the scope metadata and source supplied by the server

#### Scenario: Browse built-in Skills

- **WHEN** the server advertises `built-in-skills` and the user opens Skills
- **THEN** the browser requests built-in entries, shows their Built-in origin and Read-only status, and offers no edit or delete controls for them
- **AND** same-name user entries retain their own labels and actions

#### Scenario: Use a server without the built-in layer

- **WHEN** the server does not advertise `built-in-skills`
- **THEN** the browser and picker use the existing catalog requests
