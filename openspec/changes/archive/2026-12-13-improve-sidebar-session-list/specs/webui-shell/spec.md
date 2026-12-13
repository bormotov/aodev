# Spec Delta

## ADDED Requirements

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

## MODIFIED Requirements

### Requirement: Compact sidebar layout

The expanded desktop sidebar SHALL default to 260 CSS pixels. It SHALL show a compact primary New chat link, a Sessions heading, an accessible session filter with a visible placeholder, and then project-grouped sessions ending with a No project section. Each project heading SHALL identify its project. Distinguishable active, hovered, and focused session states SHALL remain available.

#### Scenario: Session sidebar order

- **WHEN** the expanded sidebar is rendered
- **THEN** New chat appears first, followed by Sessions, the session filter, and the project-grouped session list
- **AND** the No project section appears after every project group

#### Scenario: Session list density

- **WHEN** the expanded sidebar is unfiltered at 1280 × 800 CSS pixels with default browser text settings and at least 14 visible sessions in a single activity section of one project group
- **THEN** at least 14 complete rows are visible without scrolling and each row is at most 44 CSS pixels tall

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
