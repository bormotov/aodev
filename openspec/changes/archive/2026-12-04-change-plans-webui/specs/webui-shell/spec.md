# Spec Delta

## MODIFIED Requirements

### Requirement: Responsive navigation
The authenticated shell SHALL place capability-dependent Agents, Skills, and Projects links in that order in the top navigation bar alongside the System link. When the server advertises `change-plan-review`, the shell SHALL offer an Applied change plans link after the available Agents, Skills, and Projects links. Integrations SHALL be accessible through System. System and Sign out SHALL be aligned at the right side of that bar. The sidebar SHALL be dedicated to conversation navigation, offering New chat first, followed by the Sessions heading, the session text filter, and then the existing session links and list. When available, the project filter SHALL remain in the sidebar after the session text filter. The sidebar collapsed state SHALL persist on wide screens. On narrow screens the sidebar SHALL open as an overlay drawer and close on Escape, overlay activation, or selection of a navigation item.

#### Scenario: Desktop navigation placement
- **WHEN** an authenticated user views the application on a wide screen
- **THEN** the available primary links appear in the order Agents, Skills, Projects, and the top navigation bar offers System as the entry point for Integrations
- **AND** the bar omits a standalone Integrations link
- **AND** System and Sign out are aligned at its right side
- **AND** the sidebar begins with New chat, Sessions, and the session filter before session links

#### Scenario: Capability-dependent top links
- **WHEN** a server does not advertise a capability or active workspace required by a top navigation destination
- **THEN** the corresponding Skills, Agents, or Projects link is hidden
- **AND** direct route behavior remains unchanged

#### Scenario: Drawer keyboard dismissal
- **WHEN** a user opens the narrow-screen drawer and presses Escape
- **THEN** the drawer closes and focus returns to its opening control

#### Scenario: Persistent collapse
- **WHEN** a user collapses the wide sidebar and reloads
- **THEN** the sidebar remains collapsed

#### Scenario: Navigate from the top bar
- **WHEN** a user selects an available page destination from the top navigation
- **THEN** the destination opens and focus moves to its page title

#### Scenario: Navigate to Agents from the drawer
- **WHEN** a user selects Agents in the narrow-screen drawer
- **THEN** the drawer closes and focus moves to the Agents page title

#### Scenario: Navigate to Skills from the drawer
- **WHEN** a user selects Skills in the narrow-screen drawer on a server advertising skills
- **THEN** the drawer closes and focus moves to the Skills page title

#### Scenario: Navigate to Projects from the drawer

- **WHEN** a user selects Projects in the narrow-screen drawer on a server with project support
- **THEN** the drawer closes and focus moves to the Projects page title

#### Scenario: Navigate to applied plan history
- **WHEN** a reviewer selects Applied change plans in the top navigation or drawer
- **THEN** the history opens and focus moves to its title
- **AND** when the server omits `change-plan-review` the link is hidden

### Requirement: Hash routes
The UI SHALL resolve `#/`, `#/new`, `#/sessions/<id>`, `#/agents`, `#/skills`, `#/projects`, `#/system`, `#/system#<tab>` and `#/system/backends/<id>` through a shared route table as well as `#/change-plans` and `#/change-plans/<id>`, and render unknown routes inside the authenticated shell. Reloading a route SHALL retain that destination. The legacy `#/integrations` route SHALL replace its history entry with `#/system#integrations`. A System route with an unknown or unavailable tab SHALL display the default System tab.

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

#### Scenario: Open an existing Integrations bookmark
- **WHEN** an authenticated user opens `#/integrations`
- **THEN** the browser shows `#/system#integrations` and System opens with Integrations selected if available
- **AND** Back returns to the preceding history entry

#### Scenario: Open or reload an applied plan detail
- **WHEN** an authenticated user opens or reloads `#/change-plans/<id>`
- **THEN** a supporting server's applied plan detail or its error state opens inside the shell
- **AND** on a server without enhanced plan review the shell shows an unavailable state and issues no plan request
