# Spec Delta

## ADDED Requirements

### Requirement: Creation dates survive OpenSpec reads

Active and archived summaries and details SHALL expose the same declared `created` calendar date as an optional nullable HTTP string with format `date` (YYYY-MM-DD). Servers and clients SHALL treat it as a calendar date independent of time zone. Missing or invalid metadata SHALL yield an unknown date without failing the read. The separate `modified_at` timestamp SHALL retain its meaning.

#### Scenario: Equivalent date representations

- **WHEN** a change declares 2026-12-01 as a quoted or unquoted YAML date
- **THEN** its summary and detail both return "2026-12-01" even after archival under a later date
- **AND** clients in different time zones display the same day

#### Scenario: Unavailable date

- **WHEN** creation metadata is absent or invalid, or an older response omits the field
- **THEN** the change remains usable with an unknown creation date and no substitute from modification time or archive name

### Requirement: Project change navigator

The Project view SHALL show two independently collapsible groups, Current and Archived, styled like the main sidebar. Each row SHALL show a readable name and right-aligned completed/total task count. Within each group, dates SHALL sort newest first with unknown dates last and full names ascending for ties. The navigator SHALL support filtering by name, independent scrolling, keyboard operation and resizing.

#### Scenario: Find a change

- **WHEN** a user filters the list and selects an archived change
- **THEN** matching rows retain their group and order, the selection is highlighted and clearing the filter restores all rows
- **AND** the archive date prefix is hidden in the label while the full identity selects the correct document

#### Scenario: Dates and counts

- **WHEN** an older change was modified more recently than a newer one and a third change has no creation date or tasks
- **THEN** the newer change appears first and the undated change appears last with 0/0

### Requirement: Project artifact reading

The Project view SHALL show change metadata, progress, artifact tabs and statuses, delta capability selection, manual refresh and active change link copying. Tasks SHALL appear once on the Tasks tab with their headings, order, nesting and read-only completion state. Prose SHALL wrap including long tokens. Tables and preformatted blocks SHALL preserve unwrapped content with local horizontal scrolling.

#### Scenario: Switch documents

- **WHEN** the user switches from Tasks to Design and then to Specs
- **THEN** the task list is absent beneath those documents and the selected delta can be read with its status or skipped state

#### Scenario: Wide content

- **WHEN** a document includes a long URL, wide table and long code line
- **THEN** the URL wraps and each overflowing table or code block scrolls independently without widening the page

### Requirement: Compact OpenSpec controls in Session view

Session view SHALL keep sequential list and detail navigation, archive, checklist and live updates. Navigation and actions SHALL use buttons. Icon buttons SHALL have a descriptive title and accessible name with no visible text label. All OpenSpec commands SHALL be icon-only. Change names, document tabs and content SHALL remain readable.

#### Scenario: Invoke a command

- **WHEN** a user focuses or hovers over a command such as Apply
- **THEN** its name is available and the agent-turn indicator remains visible
- **AND** activation submits the existing command once to the current session with the applicable change name

#### Scenario: Disabled command

- **WHEN** an action is unavailable
- **THEN** its button cannot submit a turn and the reason remains accessible without relying on hover

#### Scenario: Navigate using buttons

- **WHEN** a user opens a change, copies its link, refreshes and returns to the list via keyboard
- **THEN** navigation retains the session and existing route history semantics without submitting a turn

## MODIFIED Requirements

### Requirement: Read OpenSpec on the project page

The project page SHALL offer OpenSpec when the server advertises openspec and the project has a directory and enabled support. It SHALL present a change navigator beside the selected document on wide screens and stack them on narrow screens, retaining compatibility notices and manual refresh without requiring a session. Actions that send text to a conversation SHALL be omitted here.

#### Scenario: Browse without a conversation

- **WHEN** the user opens a project change, selects an artifact and browses the archive
- **THEN** the content remains readable on wide and narrow screens and no session is created or selected
- **AND** a project change link restores the change on reload and Back returns to the previous view

#### Scenario: Keep session actions

- **WHEN** the same change is opened through its session panel link
- **THEN** the session context, live updates and eligible chat actions remain available

#### Scenario: No support

- **WHEN** support is unavailable or disabled for a project
- **THEN** its OpenSpec tab is absent and the project page issues no OpenSpec reads
