# webui-shell Specification

## Purpose

Provide a consistent, accessible frame and navigation for authenticated WebUI pages and a useful startup destination.

## Requirements

### Requirement: Authenticated page shell
Authenticated routes SHALL share a sidebar, a single page header, main content and an optional page-defined footer. The page content SHALL scroll independently of its header and footer. Chat transcript auto-scroll SHALL use that region. Connection and sign-in screens SHALL remain outside the shell.

#### Scenario: Chat and non-chat pages
- **WHEN** a user navigates between a chat and System
- **THEN** the chat composer appears in the footer and the footer collapses on System

### Requirement: Compact page header
The page header SHALL contain the page title, breadcrumbs for nested pages and any page actions. The product mark and wide-screen collapse control SHALL appear in the sidebar. At narrow widths the drawer opener SHALL be available in the page header. The product header SHALL use minimal vertical space while keeping the app name visible.

#### Scenario: Desktop header height
- **WHEN** an authenticated page is viewed at 1280 × 800 CSS pixels with default browser text settings
- **THEN** there is one page header of at most 48 CSS pixels and no global top bar above it
- **AND** the app-name header remains compact

### Requirement: Product mark identifies the UI release
The authenticated shell's `aodev` product mark SHALL expose the WebUI release version in its hover hint.

#### Scenario: Inspect the product mark
- **WHEN** a user hovers over or focuses the `aodev` product mark
- **THEN** its hint identifies the running WebUI release version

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

### Requirement: Compact sidebar layout

The expanded desktop sidebar SHALL default to 260 CSS pixels. It SHALL show a compact primary New chat link, a Sessions heading, an accessible session filter with a visible placeholder, and then project-grouped sessions ending with a No project section. Each project heading SHALL identify its project. Distinguishable active, hovered, and focused session states SHALL remain available.

#### Scenario: Session sidebar order

- **WHEN** the expanded sidebar is rendered
- **THEN** New chat appears first, followed by Sessions, the session filter, and the project-grouped session list
- **AND** the No project section appears after every project group

#### Scenario: Session list density

- **WHEN** the expanded sidebar is unfiltered at 1280 × 800 CSS pixels with default browser text settings and at least 14 visible sessions in a single activity section of one project group
- **THEN** at least 14 complete rows are visible without scrolling and each row is at most 44 CSS pixels tall

### Requirement: Resize the expanded desktop sidebar
The expanded desktop sidebar SHALL provide a vertical separator that resizes it by pointer dragging or keyboard adjustment. Its width SHALL remain within a bounded minimum and maximum and SHALL persist per browser across reloads. The default width SHALL be 260 CSS pixels, and Home or a double-click SHALL restore it. The separator SHALL not be exposed in the narrow-screen overlay drawer or while the sidebar is collapsed.

#### Scenario: Drag the sidebar wider
- **WHEN** a user drags the separator to the right
- **THEN** the sidebar widens within its maximum bound
- **AND** the chosen width applies to the current layout immediately
- **AND** reloading the page restores that width

#### Scenario: Adjust with the keyboard
- **WHEN** the separator has focus and the user presses ArrowLeft or ArrowRight
- **THEN** the sidebar width decreases or increases by a small step
- **WHEN** the user holds Shift while pressing either arrow
- **THEN** the step is larger

#### Scenario: Restore the default width
- **WHEN** the user presses Home or double-clicks the separator
- **THEN** the sidebar returns to 260 CSS pixels
- **AND** the stored width preference is removed

#### Scenario: Respect the width bounds
- **WHEN** a drag or keyboard adjustment would move the width beyond its minimum or maximum
- **THEN** the sidebar stops at the bound
- **AND** the separator reports the applied width

#### Scenario: Narrow-screen drawer
- **WHEN** the viewport uses the narrow-screen overlay drawer
- **THEN** the resize separator is not shown or operable
- **AND** the drawer keeps its existing overlay width behavior

#### Scenario: Collapsed sidebar
- **WHEN** the desktop sidebar is collapsed
- **THEN** the resize separator is hidden
- **AND** expanding the sidebar restores the remembered width

### Requirement: Accessible page navigation
The shell SHALL provide navigation, banner and main landmarks, a skip link, keyboard-operable navigation and visible focus styles. Route changes SHALL move focus to the page title, except that landing on a session SHALL focus its composer. Route-change focus SHALL be applied before the destination is painted, so a keystroke typed as the destination appears is delivered to the focused control.

#### Scenario: Navigate to System
- **WHEN** a user navigates to System
- **THEN** focus moves to the System page title

#### Scenario: Type as a session opens
- **WHEN** a user starts typing a prompt as a session destination appears
- **THEN** the session composer already holds focus
- **AND** the first typed character appears in the composer

### Requirement: Group loaded sessions by project

The sidebar SHALL group loaded sessions by stored project. Every project in the active workspace SHALL appear as a group in server order, including projects with no loaded sessions. Sessions with no project SHALL appear in a final No project section below all project groups. Within each group, the sidebar SHALL nest branches and delegated sessions under their loaded immediate parent from the same group. Each additional level SHALL be indented. Root trees SHALL be ordered by the newest displayed update in each tree within their section, and sibling trees SHALL follow the same order beneath their parent.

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

#### Scenario: Indent branches and delegated sessions

- **WHEN** a loaded project or projectless conversation has a loaded branch, and that branch has a loaded delegated subagent session that is eligible for display
- **THEN** the branch appears one level below its parent and the delegated session appears one further level below the branch
- **AND** each row appears once and its link opens its own session

#### Scenario: Parent is unavailable

- **WHEN** an otherwise visible child has no loaded parent in its group
- **THEN** the child is navigable at the top level of its own group
- **AND** the child moves beneath its parent if a later page supplies that parent in the same group

#### Scenario: Projects are unavailable

- **WHEN** the sidebar uses the ungrouped session list because no project workspace is available
- **THEN** loaded branches and delegated sessions still nest under their loaded parents when they share the same stored project membership

### Requirement: Filter loaded sessions

The session text filter SHALL apply only to sessions already loaded from the server, and the sidebar SHALL communicate that limitation. A filter SHALL show matching rows of any age within their project groups, include their loaded ancestors in the same group for context, and hide project groups without matches. Clearing the filter SHALL restore each project's prior older-session visibility.

#### Scenario: Filter loaded sessions

- **WHEN** a user enters a filter
- **THEN** matching loaded sessions are shown within their project groups even if their older rows were hidden
- **AND** a matching descendant appears below its loaded ancestor path
- **AND** project groups without matches are hidden while the filter is active
- **AND** unloaded sessions are not searched

#### Scenario: Clear the filter

- **WHEN** a user clears the filter
- **THEN** every loaded project group and the No project section appear again
- **AND** each project returns to the older-session visibility it had before filtering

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

The sidebar SHALL group only sessions loaded from the server. It SHALL retain one cursor-based Load more action after the grouped sections while another session page exists. Later pages SHALL be integrated under the same tree, time-window, and ordering rules. A project's Older sessions action SHALL reveal only its loaded rows and retain that visibility for subsequently loaded rows.

#### Scenario: Load an older page

- **WHEN** loaded sessions span one page and another page exists
- **THEN** the sidebar shows one Load more action after the No project section
- **AND** activating it adds the next page's sessions to their project groups
- **AND** the current conversation remains open

#### Scenario: Load more after revealing older sessions

- **GIVEN** the older rows of one project have been revealed and those of another project are hidden
- **WHEN** the user loads another page containing older sessions from both projects
- **THEN** the newly loaded older sessions appear in the first project
- **AND** the second project's newly loaded older rows stay hidden except where needed for visible paths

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

### Requirement: Session sidebar marks failed reads
The session sidebar SHALL show a small dot matching the System error indicator before each visible error notice for loading project choices, loading sessions, and checking for plans awaiting review. Each notice SHALL retain its readable error text and operable Retry button. Each dot SHALL appear only with its corresponding error notice.

#### Scenario: The API connection drops
- **WHEN** enabled reads for project choices, sessions, and plans awaiting review all fail and their error notices appear
- **THEN** each of the three sidebar notices begins with one error dot
- **AND** already-loaded sessions remain available for navigation

#### Scenario: One read fails and then recovers
- **WHEN** only one of the three sidebar reads shows an error notice
- **THEN** only that notice has a dot
- **WHEN** a retry or later refresh successfully completes that read
- **THEN** its error notice and dot disappear without reloading the page

#### Scenario: No sidebar read has a visible error
- **WHEN** the applicable sidebar reads are loading or have succeeded and no corresponding error notice is displayed
- **THEN** the sidebar shows no dot for those reads
- **AND** project choices and plan checks that are unavailable for the current connection show no dot

#### Scenario: The notice wraps in the navigation drawer
- **WHEN** an error notice wraps in the narrow-screen navigation drawer
- **THEN** its dot stays aligned with the first line
- **AND** its text remains readable and its Retry button remains keyboard operable

### Requirement: Show project sessions by recent activity

The unfiltered sidebar SHALL place each displayed project tree in Today, Yesterday, or Older by the most recent `updated_at` among its displayed rows. Today covers ages under 24 hours, Yesterday covers 24 to under 48 hours, and Older starts at 48 hours. Within a project, nonempty sections SHALL appear in that order. These windows SHALL use elapsed time and update as sessions cross their boundaries.

#### Scenario: Group sessions at the time boundaries

- **GIVEN** a project has unrelated sessions aged 23 hours 59 minutes, 24 hours, 47 hours 59 minutes, and 48 hours by last update
- **WHEN** the unfiltered sidebar is shown
- **THEN** Today contains the first session and Yesterday contains the next two
- **AND** the fourth session is available through the Older sessions action

#### Scenario: Keep the path to a recent branch

- **GIVEN** a branch updated an hour ago and its loaded parent was last updated three days ago
- **WHEN** the project's older rows are hidden
- **THEN** the parent appears once in Today with the branch nested beneath it
- **AND** an unrelated three-day-old sibling stays hidden

#### Scenario: Reclassify an open sidebar

- **GIVEN** a session in Today is about to become 24 hours old
- **WHEN** the boundary passes while the sidebar is open
- **THEN** its tree moves to Yesterday if no other visible row in that tree is newer

### Requirement: Reveal older project sessions on demand

Each project SHALL initially hide loaded rows aged 48 hours or more and offer a keyboard-operable Older sessions action when it has hidden rows. Activating it SHALL reveal all loaded rows in that project while preserving the tree. A loaded selected row and the loaded ancestors of any visible row SHALL be visible even with older rows hidden. Projectless sessions SHALL have no age cut-off.

#### Scenario: Reveal older sessions for one project

- **GIVEN** two projects have hidden older sessions and the first project has no recent sessions
- **WHEN** the user activates Older sessions in the first project
- **THEN** all loaded sessions in that project become visible, including older descendants of recent trees when present
- **AND** the other project keeps its older rows hidden

#### Scenario: Navigate directly to an older session

- **GIVEN** an older session and its ancestors are in the loaded project list
- **WHEN** the user opens the older session directly
- **THEN** its sidebar row is visible and marked current with its ancestor path
- **AND** unrelated older rows stay hidden in a project whose older rows have not been revealed

#### Scenario: No additional older rows

- **WHEN** every loaded row in a project is already visible
- **THEN** the sidebar offers no action to reveal additional older rows in that project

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
