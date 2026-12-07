# Spec Delta

## MODIFIED Requirements

### Requirement: Responsive navigation
The authenticated shell SHALL place capability-dependent Agents, Skills, and Projects links in that order in the top navigation bar alongside the System link. When the server advertises `change-plan-review`, the shell SHALL offer a `Planned config changes` link in the top navigation only when the applied-plan list is known to contain at least one record; the link SHALL appear immediately before System. Until that list loads successfully, including when it fails to load, the top link SHALL remain available. Integrations SHALL be accessible through System. System and Sign out SHALL be aligned at the right side of that bar. The sidebar SHALL be dedicated to conversation navigation, offering New chat first, followed by the Sessions heading, the session text filter, and then project-grouped session navigation. When projects are available, a final No project section SHALL list projectless sessions. The sidebar collapsed state SHALL persist on wide screens. On narrow screens the sidebar SHALL open as an overlay drawer and close on Escape, overlay activation, or selection of a navigation item.

#### Scenario: Desktop navigation placement
- **WHEN** an authenticated user views the application on a wide screen with at least one applied plan
- **THEN** the available primary links appear in the order Agents, Skills, Projects, and Planned config changes appears immediately before System
- **AND** the top navigation omits a standalone Integrations link
- **AND** System and Sign out are aligned at the right side of that bar
- **AND** the sidebar begins with New chat, Sessions, the session filter, and project-grouped sessions before the No project section

#### Scenario: Hide an empty applied-plan destination
- **WHEN** the applied-plan list loads successfully and contains no records
- **THEN** the top navigation omits Planned config changes
- **AND** the drawer history link and direct route behavior remain unchanged

#### Scenario: Keep the destination while history is unresolved
- **WHEN** the applied-plan list has not loaded successfully or its read fails
- **THEN** the top navigation keeps Planned config changes available when `change-plan-review` is advertised

#### Scenario: Capability-dependent top links
- **WHEN** a server does not advertise a capability or active workspace required by a top navigation destination
- **THEN** the corresponding Skills, Agents, Projects, or plan-review link is hidden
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
- **WHEN** a reviewer selects Planned config changes in the top navigation or Applied change plans in the drawer
- **THEN** the history opens and focus moves to its title
- **AND** when the server omits `change-plan-review` the links are hidden

### Requirement: Compact sidebar layout
The expanded desktop sidebar SHALL default to 260 CSS pixels. It SHALL show a compact primary New chat link, a Sessions heading, an accessible session filter with a visible placeholder, and then project-grouped sessions ending with a No project section. Each project heading SHALL identify its project. Distinguishable active, hovered, and focused session states SHALL remain available.

#### Scenario: Session sidebar order
- **WHEN** the expanded sidebar is rendered
- **THEN** New chat appears first, followed by Sessions, the session filter, and the project-grouped session list
- **AND** the No project section appears after every project group

#### Scenario: Session list density
- **WHEN** the expanded sidebar is unfiltered at 1280 × 800 CSS pixels with default browser text settings and at least 14 loaded sessions in one project group
- **THEN** at least 14 complete rows are visible without scrolling and each row is at most 44 CSS pixels tall

### Requirement: Hash routes
The UI SHALL resolve `#/`, `#/new`, `#/new/<project-id>`, `#/sessions/<id>`, `#/agents`, `#/skills`, `#/projects`, `#/system`, `#/system#<tab>`, `#/system/backends/<id>` and `#/system/integrations/<id>` through a shared route table as well as `#/change-plans` and `#/change-plans/<id>`, and render unknown routes inside the authenticated shell. Reloading a route SHALL retain that destination. The legacy `#/integrations` route SHALL replace its history entry with `#/system#integrations`. A System route with an unknown or unavailable tab SHALL display the default System tab.

#### Scenario: Unknown route
- **WHEN** an authenticated user opens an unrecognized hash route
- **THEN** a page-not-found view appears inside the shell

#### Scenario: Open or reload Agents
- **WHEN** an authenticated user opens or reloads `#/agents`
- **THEN** the Agents page opens inside the authenticated shell

#### Scenario: Open or reload New chat for a project
- **WHEN** an authenticated user opens or reloads `#/new/<project-id>`
- **THEN** New chat opens inside the authenticated shell
- **AND** the project picker selects that project when it is eligible in the active workspace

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

#### Scenario: Navigate between integration details
- **WHEN** an authenticated operator on a supporting server selects Exa from the Integrations list and then selects Tavily
- **THEN** the address follows each selection as `#/system/integrations/<id>`
- **AND** Back restores Exa, Forward restores Tavily, and reloading either detail URL opens System → Integrations with the addressed entry selected

## REMOVED Requirements

### Requirement: Group and filter loaded sessions
**Reason**: Calendar-date grouping is replaced by stored-project grouping, with projectless sessions in a final section and the same loaded-only text filter.
**Migration**: Use project sections to browse sessions and the session text filter to narrow loaded rows. Date buckets remain only in compact last-activity labels. No API or stored-data migration is required.

### Requirement: Filter the session sidebar by project
**Reason**: Project grouping makes the separate project filter redundant: every project now has its own visible section, and the text filter still narrows loaded sessions.
**Migration**: Use the project groups to browse a project and the session text filter to narrow loaded rows. Load more continues to append older sessions to their groups. No API or stored-data migration is required.

## ADDED Requirements

### Requirement: Group loaded sessions by project
The sidebar SHALL group loaded sessions by stored project. Every project in the active workspace SHALL appear as a group in server order, including projects with no loaded sessions. Sessions with no project SHALL appear in a final No project section below all project groups. Sessions within each group SHALL retain newest-updated-first order.

#### Scenario: Group sessions by project
- **WHEN** the sidebar shows loaded sessions from two projects and one projectless session
- **THEN** each project's sessions appear under that project's heading
- **AND** the projectless session appears in the No project section below both project groups

#### Scenario: Show an empty project
- **WHEN** a project in the active workspace has no loaded sessions
- **THEN** its project group heading still appears
- **AND** its New chat action remains available

#### Scenario: Project names are unavailable
- **WHEN** the project list request fails
- **THEN** already-loaded sessions remain navigable
- **AND** the sidebar offers a retry for the project choices

### Requirement: Filter loaded sessions
The session text filter SHALL apply only to sessions already loaded from the server, and the sidebar SHALL communicate that limitation. A filter SHALL show matching rows within their project groups and hide project groups without matches.

#### Scenario: Filter loaded sessions
- **WHEN** a user enters a filter
- **THEN** matching loaded sessions are shown within their project groups
- **AND** project groups without matches are hidden while the filter is active
- **AND** unloaded sessions are not searched

#### Scenario: Clear the filter
- **WHEN** a user clears the filter
- **THEN** every loaded project group and the No project section appear again

### Requirement: Create a session in a project from the sidebar
When projects and agents are available, each project group heading SHALL offer a plus-icon New chat action. The action SHALL name the project in its accessible name and SHALL open New chat with that project preselected. The action SHALL remain available for a project with no loaded sessions, and SHALL be hidden when the connection does not support agent-based session creation.

#### Scenario: Open New chat from a project heading
- **WHEN** a user activates the plus action beside a project name
- **THEN** New chat opens with that project selected in the project picker
- **AND** the address identifies the project so a reload retains the selection

#### Scenario: Create the first session in a project
- **WHEN** a project has no loaded sessions and its plus action is activated
- **THEN** New chat opens with that project selected

#### Scenario: Agents are unavailable
- **WHEN** the connection does not advertise the agents capability
- **THEN** project group headings render without a New chat action
- **AND** existing session links remain operable

### Requirement: Paginate grouped sessions
The sidebar SHALL group only sessions loaded from the server. It SHALL retain one cursor-based Load more action after the grouped sections while another session page exists, and SHALL preserve each group's newest-updated-first order as later pages arrive.

#### Scenario: Load an older page
- **WHEN** loaded sessions span one page and another page exists
- **THEN** the sidebar shows one Load more action after the No project section
- **AND** activating it appends the next page's sessions to their project groups
- **AND** the current conversation remains open
