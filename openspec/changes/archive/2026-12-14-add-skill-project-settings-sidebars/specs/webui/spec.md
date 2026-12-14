# Spec Delta

## ADDED Requirements

### Requirement: Skills and Projects use secondary navigation
Each page SHALL keep the main navigation and present an independently scrollable, filterable list to the left of one detail pane. Each list SHALL remember its own adjustable width and stack above the detail on narrow screens.

#### Scenario: Resize and revisit
- **WHEN** a user drags the separator or adjusts it with arrow keys and revisits the page
- **THEN** the chosen width is restored independently of other settings pages
- **AND** Home or double-click restores automatic sizing

#### Scenario: Filter while editing
- **WHEN** a filter hides the selected item among loaded entries
- **THEN** its detail and draft remain intact and clearing the filter restores all loaded rows
- **AND** a filter with no matches shows a distinct no-results message

#### Scenario: Navigate on a narrow screen
- **WHEN** a keyboard user selects an entry in the stacked list
- **THEN** focus reaches the matching detail with visible focus and all actions remain reachable without horizontal page scrolling

### Requirement: Settings selections are addressable
Skills and Projects SHALL prompt for selection at their base addresses. Each row SHALL link to a distinct address and indicate the current selection visually and to assistive technology. Reload and browser history SHALL restore the addressed item within the available scope.

#### Scenario: Return to a later page
- **WHEN** a user opens a later-page entry, selects another, goes Back and reloads
- **THEN** the original entry and its matching detail are restored even if its page initially needs loading

#### Scenario: Missing item or failed lookup
- **WHEN** a linked item is unavailable in the current workspace or catalog
- **THEN** the page explains the missing selection and keeps navigation usable without selecting a substitute
- **AND** a failed request offers retry instead of reporting a missing item

### Requirement: Skill navigation groups entries by catalog
The Skills list SHALL group entries under Managed Skills, Project Skills and Disk Skills in that order, omitting unsupported catalogs. Each group SHALL retain its own loading, empty, retry and pagination controls. Entries within each group SHALL sort by name in ascending, case-insensitive order with numeric comparison. One name filter SHALL apply across all groups. Only managed entries SHALL open editable settings.

#### Scenario: Select namesakes
- **WHEN** managed, registered project and built-in definitions share a name
- **THEN** each has its own link with Global, project name or Built-in context respectively
- **AND** the managed link opens its editor and direct relationships
- **AND** the other links show read-only details without edit or delete actions, with the built-in entry under Disk Skills

#### Scenario: Browse during partial failure
- **WHEN** loading another page of Disk Skills fails while a managed Skill is selected
- **THEN** retry remains in Disk Skills and loaded entries, other groups and the managed draft remain usable

### Requirement: Skill IDs are unique and stable across catalogs
Every Skill catalog entry SHALL expose a UUID ID that is unique across managed and discovered Skills in the active workspace. Repeated discovery of the same Skill source and scope SHALL return the same ID. A discovered Skill exposed through different project scopes SHALL have a distinct ID per scope. Managed Skills SHALL retain their stored ID.

#### Scenario: Discover the same project Skill again
- **WHEN** the catalog is refreshed without changing a discovered Skill's source or project scope
- **THEN** the Skill retains its ID

#### Scenario: Same source is visible through different project scopes
- **WHEN** a Skill source is catalogued for two distinct project scopes
- **THEN** each catalog entry has a distinct ID while retaining its own `skill_ref`

### Requirement: Project navigation follows the active workspace
Projects SHALL present one list of active-workspace project names, with each name shown once per row. Directories SHALL remain editable in the detail form and searchable through the list filter without being repeated in each row. Selecting a project SHALL show its form, supported feature controls and direct membership together in the detail pane.

#### Scenario: Switch projects
- **WHEN** a user switches between two projects
- **THEN** the form, sessions and scoped Skills all belong to the newly selected project
- **AND** changing workspace clears any detail outside the new workspace

#### Scenario: Browse project names
- **WHEN** the project list is displayed
- **THEN** each row shows the project name once without a separate directory label or row-level Edit or Delete buttons
- **AND** selecting a row opens its settings and deletion action in the detail pane

### Requirement: Settings actions preserve list context
Skills and Projects SHALL keep the list available during creation and editing. Creation SHALL open a blank detail form. Successful saves SHALL select the saved record and confirmed deletion of the selected record SHALL return to the base page with focus on a surviving control.

#### Scenario: Create from an empty list
- **WHEN** a user creates the first project or managed Skill
- **THEN** the refreshed list marks the created entry and its settings appear alongside it

#### Scenario: Mutation fails
- **WHEN** saving fails or deletion is refused
- **THEN** the detail retains the draft or selected record and shows the failure without removing the row
