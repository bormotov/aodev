# Spec Delta

## MODIFIED Requirements

### Requirement: Responsive navigation
The authenticated shell SHALL place capability-dependent Skills, Agents, and Projects links and the System link in a top navigation bar. System and Sign out SHALL be aligned at the right side of that bar. The sidebar SHALL be dedicated to conversation navigation, offering New chat first, followed by the Sessions heading, the session text filter, and then the existing session links and list. When available, the project filter SHALL remain in the sidebar after the session text filter. The sidebar collapsed state SHALL persist on wide screens. On narrow screens the sidebar SHALL open as an overlay drawer and close on Escape, overlay activation, or selection of a navigation item.

#### Scenario: Desktop navigation placement
- **WHEN** an authenticated user views the application on a wide screen
- **THEN** Skills, Agents, Projects when available, and System appear in the top navigation bar
- **AND** System and Sign out are aligned at its right side
- **AND** the sidebar begins with New chat, Sessions, and the session filter before session links

#### Scenario: Capability-dependent top links
- **WHEN** a server does not advertise a capability or active workspace required by a top navigation destination
- **THEN** the corresponding Skills, Agents, or Projects link is hidden
- **AND** direct route behavior remains unchanged

#### Scenario: Drawer keyboard dismissal
- **WHEN** a user opens the narrow-screen session drawer and presses Escape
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

### Requirement: Compact sidebar layout
The expanded desktop sidebar SHALL default to 260 CSS pixels. It SHALL show a compact primary New chat link, a Sessions heading, an accessible session filter with a visible placeholder, and then the existing session links and grouped sessions. When projects are available, the project filter SHALL appear after the session text filter. Sticky date headings and distinguishable active, hovered, and focused session states SHALL remain available.

#### Scenario: Session sidebar order
- **WHEN** the expanded sidebar is rendered
- **THEN** New chat appears first, followed by Sessions, the session filter, and the session links and grouped list

#### Scenario: Session list density
- **WHEN** the expanded sidebar is unfiltered at 1280 × 800 CSS pixels with default browser text settings and at least 14 loaded sessions in Today
- **THEN** at least 14 complete rows are visible without scrolling and each row is at most 44 CSS pixels tall
