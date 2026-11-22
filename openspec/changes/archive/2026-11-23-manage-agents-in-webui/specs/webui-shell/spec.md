# WebUI Shell Spec Delta

## MODIFIED Requirements

### Requirement: Responsive navigation
The sidebar SHALL offer New chat, a session filter, grouped sessions, Agents on servers advertising `agents`, System with a connection indicator, and Sign out. Its collapsed state SHALL persist on wide screens. On narrow screens it SHALL open as an overlay drawer and close on Escape, overlay activation, or selection of a navigation item.

#### Scenario: Drawer keyboard dismissal
- **WHEN** a user opens the narrow-screen drawer and presses Escape
- **THEN** the drawer closes and focus returns to its opening control

#### Scenario: Persistent collapse
- **WHEN** a user collapses the wide sidebar and reloads
- **THEN** the sidebar remains collapsed

#### Scenario: Navigate to Agents from the drawer
- **WHEN** a user selects Agents in the narrow-screen drawer
- **THEN** the drawer closes and focus moves to the Agents page title

### Requirement: Resolve startup landing
After authentication, `#/` SHALL request the newest updated session from the server with limit 1. If one exists, the UI SHALL replace the history entry with its session route and focus the composer. If none exists, it SHALL replace the entry with `#/new`. New chat SHALL preselect the last successfully used agent for that API base URL if it is still active.

#### Scenario: Existing session
- **WHEN** the root route resolves to a session
- **THEN** the most recently updated session opens and Back does not revisit the landing route

#### Scenario: No sessions
- **WHEN** the lookup returns no sessions
- **THEN** the new-chat page opens with the last used agent selected if it is still active on that server

#### Scenario: No eligible remembered agent
- **WHEN** no agent was remembered for the server or the remembered agent is archived or missing
- **THEN** New chat requires the user to select an active agent before it can submit

### Requirement: Recover landing lookup failure
A non-authentication failure of the landing lookup SHALL open the new-chat page inside the shell and display a retry banner. A 401 SHALL follow the existing sign-in behavior.

#### Scenario: Lookup fails
- **WHEN** the session lookup fails due to a network or server error
- **THEN** New chat remains usable when the server supports agents and retry repeats the lookup

### Requirement: Hash routes
The UI SHALL resolve `#/`, `#/new`, `#/sessions/<id>`, `#/agents`, `#/system`, `#/system#<tab>` and `#/system/backends/<id>` through a shared route table and render unknown routes inside the authenticated shell. Reloading a route SHALL retain that destination. A System route with an unknown or unavailable tab SHALL display the default System tab.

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
