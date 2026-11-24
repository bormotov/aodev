# WebUI Shell Spec Delta

## MODIFIED Requirements

### Requirement: Responsive navigation
The sidebar SHALL offer New chat, a session filter, grouped sessions, Agents on servers advertising `agents`, Skills on servers advertising `skills`, Projects on servers advertising `projects` with an active workspace, System with a connection indicator, and Sign out. Its collapsed state SHALL persist on wide screens. On narrow screens it SHALL open as an overlay drawer and close on Escape, overlay activation, or selection of a navigation item.

#### Scenario: Drawer keyboard dismissal
- **WHEN** a user opens the narrow-screen drawer and presses Escape
- **THEN** the drawer closes and focus returns to its opening control

#### Scenario: Persistent collapse
- **WHEN** a user collapses the wide sidebar and reloads
- **THEN** the sidebar remains collapsed

#### Scenario: Navigate to Agents from the drawer
- **WHEN** a user selects Agents in the narrow-screen drawer
- **THEN** the drawer closes and focus moves to the Agents page title

#### Scenario: Navigate to Skills from the drawer
- **WHEN** a user selects Skills in the narrow-screen drawer on a server advertising skills
- **THEN** the drawer closes and focus moves to the Skills page title

#### Scenario: Navigate to Projects from the drawer

- **WHEN** a user selects Projects in the narrow-screen drawer on a server with project support
- **THEN** the drawer closes and focus moves to the Projects page title

### Requirement: Group and filter loaded sessions
The sidebar SHALL group loaded sessions by local calendar date derived from `updated_at`: Today, Yesterday, Previous 7 days (the seven calendar dates preceding Yesterday), and Older. The text filter SHALL apply only to loaded sessions and communicate that limitation.

#### Scenario: Date boundary
- **WHEN** a session was updated before local midnight on the preceding calendar day
- **THEN** it appears under Yesterday regardless of UTC date

#### Scenario: Filter loaded sessions
- **WHEN** a user enters a filter
- **THEN** matching loaded sessions are shown within their date groups and unloaded sessions are not searched

### Requirement: Hash routes
The UI SHALL resolve `#/`, `#/new`, `#/sessions/<id>`, `#/agents`, `#/skills`, `#/projects`, `#/system`, `#/system#<tab>` and `#/system/backends/<id>` through a shared route table and render unknown routes inside the authenticated shell. Reloading a route SHALL retain that destination. A System route with an unknown or unavailable tab SHALL display the default System tab.

#### Scenario: Unknown route
- **WHEN** an authenticated user opens an unrecognized hash route
- **THEN** a page-not-found view appears inside the shell

#### Scenario: Open or reload Agents
- **WHEN** an authenticated user opens or reloads `#/agents`
- **THEN** the Agents page opens inside the authenticated shell

#### Scenario: Open or reload a tab link
- **WHEN** a user opens or reloads `#/system#backends`
- **THEN** the WebUI shows the Backends tab as selected

#### Scenario: Navigate between tabs
- **WHEN** a user selects Server, then Backends, then uses browser Back and Forward
- **THEN** the URL and visible tab follow each history entry

#### Scenario: Open a tab for a section absent from the snapshot
- **WHEN** a user opens a System link to an additional section that is absent
- **THEN** the System tab is selected and the runtime overview remains available

#### Scenario: Open or reload Skills
- **WHEN** an authenticated user opens or reloads `#/skills`
- **THEN** the Skills page or capability-unavailable state opens inside the authenticated shell

#### Scenario: Open or reload Projects

- **WHEN** an authenticated user opens or reloads `#/projects`
- **THEN** the Projects page opens inside the shell if an active workspace supports projects
- **AND** otherwise the shell shows a project-unavailable state and the UI issues no project requests

## ADDED Requirements

### Requirement: Filter the session sidebar by project

When projects are available, the sidebar SHALL offer a project filter with All projects as its default, including projectless sessions. A selected project SHALL scope session results before pagination, and the sidebar SHALL retain date groups and the text filter within that result. Clearing the selection SHALL restore all sessions.

#### Scenario: Select a project when other session pages are loaded

- **WHEN** the user selects a project
- **THEN** the list starts at the first page for that project
- **AND** loading more continues within that project
- **AND** the current conversation remains open

#### Scenario: Clear an unavailable project filter

- **WHEN** the active workspace changes or the selected project is reported missing
- **THEN** the sidebar clears the selection and lists sessions across projects again

#### Scenario: Loading project choices fails

- **WHEN** the projects request fails
- **THEN** the sidebar offers a retry for the project choices and the unfiltered session list remains usable
