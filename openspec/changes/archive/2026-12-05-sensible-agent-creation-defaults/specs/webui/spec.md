# Spec Delta

## MODIFIED Requirements

### Requirement: Agent forms manage Skill attachments

On servers advertising skills, Agent create/edit forms SHALL offer labelled multiple selection with Skill names and descriptions and access to all list pages. With `skill-references`, the selection SHALL use qualified references from the managed list and supported Skill catalogs, show scope for namesakes, and submit `skill_refs`. With only the legacy capability, it SHALL use managed IDs and `skill_ids`. Edit selections SHALL initialize from saved attachments. Selections SHALL preserve retained order across pagination and retries. Editing SHALL send attachments only when the selection changes.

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

## ADDED Requirements

### Requirement: New agents start with Skill defaults

In the Agent create form, the WebUI SHALL preselect every attachable Built-in and System Skill available through supported catalogs. With Workspace scope selected, it SHALL also preselect attachable Skills belonging to the selected workspace and its projects. With Global scope selected, only Built-in and System Skills SHALL be selected automatically.

#### Scenario: Create a global agent with defaults

- **WHEN** the user opens a new agent draft and the supported Skill catalogs load successfully
- **THEN** all Built-in and System Skills are selected, including entries from later pages and distinct references for namesakes
- **AND** workspace and project options remain available for manual selection under the existing eligibility rules
- **AND** saving submits the selected references or legacy managed IDs through the existing Agent create request

#### Scenario: Choose Workspace scope

- **WHEN** the user switches a new draft from Global to Workspace scope
- **THEN** eligible Skills from the selected workspace and its projects are preselected in addition to the Built-in and System defaults
- **AND** the WebUI submits a reference shared by multiple catalogs at most once

#### Scenario: Resolve Skill defaults before creating an agent

- **WHEN** the supported catalogs are still loading pages required to determine Skill defaults
- **THEN** the create form shows loading and waits to save until those requests finish
- **WHEN** a required catalog request fails
- **THEN** the form identifies the incomplete defaults, retains the draft, and allows retry or saving with the selections already shown

#### Scenario: Create on a server with legacy Skill selection

- **WHEN** the server advertises Skills without qualified references
- **THEN** the form preselects the managed System Skills by ID using the legacy selection field
- **AND** the form uses the existing capability checks for catalog requests and controls

### Requirement: Manual Skill choices survive workspace changes

The Agent create form SHALL remember manual inclusion and exclusion by attachment identity for the life of the draft. Scope changes SHALL update automatic scoped defaults, while catalog loading, retries and scope changes SHALL preserve manual choices. Existing attachment eligibility SHALL govern which references can be saved.

#### Scenario: Return to Global after customizing a workspace draft

- **GIVEN** a workspace draft has an automatically selected project Skill, a manually deselected workspace Skill and a manually selected Skill eligible for a global agent
- **WHEN** the user switches to Global
- **THEN** the untouched project default is dropped and the manual selection and exclusion are retained
- **WHEN** the user switches back to Workspace
- **THEN** the untouched project default returns and the explicitly deselected workspace Skill stays unchecked

#### Scenario: A manual selection becomes ineligible

- **WHEN** a workspace change makes a manually selected Skill ineligible
- **THEN** the form retains that choice in the draft, allows its removal, and applies the existing scope validation to saving
- **AND** returning to an eligible scope restores the choice without requiring the user to select it again

### Requirement: Agent forms offer bulk Skill selection

The Agent create and edit forms SHALL provide keyboard-operable Select all and Clear controls for Skills. Select all SHALL select all attachable catalog options for the current scope, including options on later pages. Clear SHALL remove every selected attachment. Both actions SHALL apply independently of Skill source filters and SHALL count as manual actions in a create draft.

#### Scenario: Select all with a Skill source filter active

- **WHEN** the user filters to Built-in Skills and activates Select all
- **THEN** the form selects all attachable Skill options, including other sources and options from later pages, while retaining the source filter
- **AND** existing selections keep their order and each additional attachment is selected once

#### Scenario: Clear a filtered selection

- **WHEN** the user activates Clear while some selected Skills are hidden by a filter
- **THEN** the selection is empty, including hidden or unavailable attachments
- **AND** a later scope change or catalog retry preserves the explicit exclusions for the cleared choices

#### Scenario: Select all encounters an incomplete catalog

- **WHEN** a catalog page needed for Select all fails to load
- **THEN** the form keeps the previous selection and offers a retry

#### Scenario: Open edit with catalog entries absent from the saved selection

- **WHEN** a user opens an existing agent while catalogs load or additional entries arrive
- **THEN** the form shows the saved Skill selection and leaves other entries unchecked until the user selects them
- **AND** changing unrelated settings omits the attachment fields from the patch

### Requirement: New agents enable capability-gated tool defaults

When the server advertises `agent-memory-tools`, the Agent create form SHALL select every memory tool by default. When it advertises `agent-system-information`, the create form SHALL enable system information tools by default. Both selections SHALL be submitted through the existing create fields. Edit forms SHALL initialize from the saved values instead.

#### Scenario: Create with memory tool defaults

- **WHEN** the user opens a new agent draft on a server advertising memory tools
- **THEN** every memory tool is selected and the create request includes them in the existing order
- **AND** the user can deselect any of them before saving

#### Scenario: Create with system information defaults

- **WHEN** the user opens a new agent draft on a server advertising system information tools
- **THEN** the system information opt-in is enabled and the create request includes it

#### Scenario: Edit keeps saved tool choices

- **WHEN** the user opens an existing agent
- **THEN** memory tools and the system information opt-in use the saved values rather than create defaults
