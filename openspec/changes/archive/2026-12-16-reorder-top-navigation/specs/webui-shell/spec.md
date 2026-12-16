# Spec Delta

## MODIFIED Requirements

### Requirement: Responsive navigation
The authenticated shell SHALL place capability-dependent Projects, Agents, Roles, and Skills links in that order in the top navigation bar alongside the System link. When the server advertises `change-plan-review`, the shell SHALL offer a `Planned config changes` link in the top navigation only when the applied-plan list is known to contain at least one record; the link SHALL appear immediately before System. Until that list loads successfully, including when it fails to load, the top link SHALL remain available. Integrations SHALL be accessible through System. System and Sign out SHALL be aligned at the right side of that bar. The sidebar SHALL be dedicated to conversation navigation, offering New chat first, followed by the Sessions heading, the session text filter, and then project-grouped session navigation. When projects are available, a final No project section SHALL list projectless sessions. The sidebar collapsed state SHALL persist on wide screens. On narrow screens the sidebar SHALL open as an overlay drawer and close on Escape, overlay activation, or selection of a navigation item.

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
