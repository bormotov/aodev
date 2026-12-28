## MODIFIED Requirements

### Requirement: Responsive navigation
The authenticated shell SHALL keep capability-dependent top links in the order below, with Integrations inside System. The sidebar SHALL offer New chat, Sessions, the session filter and project-grouped navigation in order, ending with No project when projects are supported. Wide screens SHALL persist collapse state. Narrow screens SHALL use an overlay drawer dismissed by Escape, overlay activation or selecting a destination.

#### Scenario: Apply top navigation rules at any width
- **WHEN** the authenticated shell displays its navigation
- **THEN** eligible Projects, Agents, Roles and Skills links appear in order, with System and Sign out aligned right
- **AND** with change-plan-review, Planned config changes appears immediately before System unless a successful read establishes an empty applied-plan list

#### Scenario: Desktop navigation placement
- **WHEN** an authenticated user views the application on a wide screen with all four destinations available and at least one applied plan
- **THEN** the available primary links appear in the order Projects, Agents, Roles, Skills, and Planned config changes appears immediately before System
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
- **THEN** the corresponding Projects, Agents, Roles, Skills, or plan-review link is hidden
- **AND** remaining primary links retain their relative order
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

### Requirement: Expandable project rows

Each project heading SHALL be a top-level sidebar row with a separate keyboard-operable disclosure exposing its expanded state. Session roots SHALL be indented one level under it, retaining existing tree nesting, age sections and ordering. Resolved project names SHALL link to the project independently of the disclosure. No project SHALL remain a final group with its own disclosure and no project actions.

#### Scenario: Collapse independently

- **WHEN** a user collapses an initially expanded project
- **THEN** only its descendants and age controls disappear, leaving the active conversation and other groups unchanged
- **AND** expanding it restores the previous older-session visibility

#### Scenario: Search through collapsed groups

- **WHEN** a loaded session in a collapsed group matches the filter
- **THEN** the matching path is temporarily visible
- **AND** clearing the filter restores the previous disclosure states

### Requirement: Independent project actions

A resolved project row SHALL retain the existing New chat action under its current eligibility rules and offer Project settings in its overflow menu. It SHALL show a Board shortcut matching the conversation header board icon only when the server supports the board and the project reports `board_enabled: true`. Each control SHALL have an accessible name identifying the project.

#### Scenario: Empty or collapsed project

- **WHEN** the user opens Project settings on a collapsed project or one without sessions
- **THEN** the existing Projects editor opens for that project without toggling the row or creating a session

#### Scenario: Board enabled

- **WHEN** an enabled project is shown
- **THEN** its board shortcut opens the full project Board even with no sessions
- **AND** neither the shortcut nor the project name toggles the disclosure or creates a session

#### Scenario: Board unavailable

- **WHEN** the board is off, unsupported or its state is unknown
- **THEN** the row contains no board button

## ADDED Requirements

### Requirement: Project tab navigation

A project page SHALL show the project name, settings menu and available tabs in Board, Sessions, OpenSpec order. Sessions SHALL always be present. The project name link SHALL restore the last available tab per connection, workspace and project on this device, defaulting to Board when enabled and supported, otherwise Sessions. Explicit tab links SHALL take precedence. Existing settings routes and startup SHALL remain unchanged.

#### Scenario: Visit and return

- **WHEN** a user visits Sessions in A, opens B and follows A's name after reload
- **THEN** A opens on Sessions even if Board is enabled
- **AND** A's Board shortcut still opens Board directly

#### Scenario: Restore an unavailable preference

- **WHEN** a remembered tab is no longer available
- **THEN** the project uses its default available tab without requesting disabled resources

#### Scenario: Navigate by address

- **WHEN** a user reloads a tab address or navigates Back and Forward
- **THEN** the addressed project and tab are restored independently of any open chat
- **AND** an unavailable explicit destination shows an unavailable state with a way back to accessible content and no stale data
