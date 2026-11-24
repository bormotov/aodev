# WebUI Spec Delta

## MODIFIED Requirements

### Requirement: Browse and manage sessions
The UI SHALL list sessions newest-updated first with cursor-based load more. Rows SHALL be two-line navigation links showing title or a muted dash, last activity, the configured agent's participant name when available, a nonzero message count in square brackets without the word “messages”, and running state, in that order after the title. The agent name SHALL come from the participant whose kind is `agent` and whose ID matches the session's `agent_id`; when no matching participant label is available, the name SHALL be omitted. A zero message count SHALL remain hidden. Accessible row names SHALL continue to describe the message count. New chat SHALL let users select an active agent and submit its `agent_id`, with `project_id` only when an eligible project is selected. The UI SHALL support renaming in the header and confirmed deletion from either menu.

#### Scenario: Open a session by link
- **WHEN** a user opens a hash URL for a session
- **THEN** the UI opens that session without server-side route rewriting

#### Scenario: Read compact session rows
- **WHEN** a row has an empty title, one message, a last activity time, and an agent participant label
- **THEN** it displays a muted dash with an accessible fallback name
- **AND** its metadata shows the last activity, agent name, and `[1]` in that order
- **AND** the accessible row name describes the one-message count
- **AND** session IDs and backend IDs are absent from row text

#### Scenario: Show a plural message count compactly
- **WHEN** a session row has four messages
- **THEN** its message count appears as `[4]` without the word “messages”

#### Scenario: Agent label is unavailable
- **WHEN** a session has no participant whose kind and ID match its configured agent, or that participant has no label
- **THEN** the row omits the agent name and keeps the last activity before the message count

#### Scenario: Start a conversation with an agent
- **WHEN** a user selects an active agent from the available agent pages and submits New chat
- **THEN** the WebUI posts its ID as `agent_id` without inline backend, model, prompt, or maximum steps
- **AND** it opens the returned session and remembers the agent after success

#### Scenario: No active agents
- **WHEN** agent loading completes and there are no active agents
- **THEN** New chat disables submission and links to Agents to create one

#### Scenario: The selected agent becomes unavailable
- **WHEN** creation returns `agent_archived` or `agent_not_found`
- **THEN** New chat shows the failure, refreshes the list, and clears the rejected selection so the user can choose another agent

#### Scenario: Delete a session from the list
- **WHEN** a user hovers over a row, focuses within it by keyboard, or uses touch
- **THEN** the row overflow trigger is available and exposes Delete with confirmation
- **AND** the row exposes no inline Rename or Delete action

#### Scenario: Delete an active session
- **WHEN** deletion returns `409 session_busy`
- **THEN** the UI explains that the session has a running turn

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

## ADDED Requirements

### Requirement: Manage projects in the active workspace

The Projects page SHALL list projects in the active workspace with cursor-based pagination and show each name and optional directory. Users SHALL be able to create and edit them through labelled fields for name and optional workspace-relative directory. Listing SHALL distinguish loading, empty, and failure states and allow retry.

#### Scenario: Browse multiple project pages

- **WHEN** projects span multiple pages
- **THEN** the user can load subsequent pages without duplicate records and retry a failed page request

#### Scenario: Create or edit a project

- **WHEN** the user saves a valid name and leaves the directory blank, supplies a relative directory, or clears a previously saved directory
- **THEN** the list reflects the name and optional directory returned by the server after success

#### Scenario: Project save fails

- **WHEN** the API rejects an invalid directory, a duplicate name, or another project edit
- **THEN** the form retains the draft and displays the API problem so the user can correct it

### Requirement: Confirm project deletion

The UI SHALL ask for confirmation naming the project before sending a delete request. It SHALL remove the project after a successful response and retain it on failure. For `project_in_use`, it SHALL explain that associated sessions prevent deletion.

#### Scenario: Cancel or confirm deletion

- **WHEN** the user cancels deletion
- **THEN** no delete request is sent
- **AND** confirming a later attempt sends one request and updates the list after success

#### Scenario: A project still has sessions

- **WHEN** deletion returns `project_in_use`
- **THEN** the project remains visible and the UI explains why it could not be deleted

### Requirement: Choose an optional project for a new chat

On servers advertising `projects` with an active workspace, New chat SHALL offer an optional project picker that provides access to all project pages. It SHALL default to No project. A project loading failure SHALL allow retry and a projectless submission. A selection from a previous workspace SHALL be cleared on workspace change.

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

### Requirement: Show a session's project

The conversation header SHALL show the current project name when the session has a project and the name is available. A failed project lookup SHALL leave the transcript and composer usable. Projectless sessions and legacy sessions without project metadata SHALL remain usable.

#### Scenario: Open a session after a project rename

- **WHEN** a session has a project and the API returns its renamed record
- **THEN** the header shows the current name and the session retains its project association

#### Scenario: The project cannot be resolved

- **WHEN** the session identifies a project but the UI cannot resolve its name
- **THEN** the header indicates that project information is unavailable and the user can continue the session

### Requirement: Show Skill origins in the Skills browser

The Skills page SHALL identify managed Skills as Global and label disk definitions with their Workspace or Project scope. With `project-skill-catalog`, it SHALL show registered project Skills with the current project name. Project Skill browsing SHALL support pagination and retry independently of managed Skill editing.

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
