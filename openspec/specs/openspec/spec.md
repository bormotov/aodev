# openspec Specification

## Purpose

Let a project that manages its changes with OpenSpec show that process inside aodev: opt in per project, read its changes, tasks, artifacts and archive, and start the next OpenSpec step from the session panel.

## Requirements

### Requirement: Projects opt in to OpenSpec support

Each project SHALL support optional OpenSpec support that is disabled by default, including for upgraded projects. Enabling SHALL require the project's directory to resolve and to contain an `openspec` directory. Disabling SHALL suspend every OpenSpec read for the project.

#### Scenario: Enable a project with an OpenSpec root

- **WHEN** a participant enables OpenSpec support for a project whose directory contains `openspec`
- **THEN** the project reports OpenSpec support enabled and its reads become available

#### Scenario: Project without a directory or without an OpenSpec root

- **WHEN** a participant enables OpenSpec support for a project with no directory, or whose directory has no `openspec` directory
- **THEN** the project stays disabled and the response explains which condition is missing

#### Scenario: Disable again

- **WHEN** a participant disables OpenSpec support for an enabled project
- **THEN** the project reports it disabled and OpenSpec reads for it are unavailable

### Requirement: Enabling verifies the installed OpenSpec CLI

Enabling SHALL verify the OpenSpec CLI in the project's directory against the stable 2.5.x release line (reported range `>=2.5.0 <2.6.0`). A successful check SHALL enable the project. A failed check SHALL leave it disabled and report the outcome without host paths: a missing or unreadable CLI as `openspec_cli_unavailable`, and a version outside the range as `openspec_version_unsupported` with the reported version and the supported range.

#### Scenario: Supported version

- **WHEN** the CLI reports a version inside the supported range
- **THEN** the project is enabled and reads report the checked version and the supported range

#### Scenario: Unsupported version

- **WHEN** the CLI reports a version outside the supported range
- **THEN** the project stays disabled and the response carries `openspec_version_unsupported` with the reported version and the supported range

#### Scenario: CLI missing or unreadable

- **WHEN** the CLI cannot be launched or its version cannot be determined
- **THEN** the project stays disabled and the response carries `openspec_cli_unavailable`

#### Scenario: Patch releases and build metadata

- **WHEN** the CLI reports `2.5.0`, `2.5.12` or `2.5.12+local.1` for an otherwise eligible project
- **THEN** enabling succeeds and state reports the original version and `>=2.5.0 <2.6.0`

#### Scenario: Earlier releases, future releases and prereleases

- **WHEN** the CLI reports `1.16.1`, `2.4.9`, `2.6.0`, `3.0.0` or `2.5.1-rc.1`
- **THEN** enabling returns `409 openspec_version_unsupported` with the reported version and `>=2.5.0 <2.6.0`

### Requirement: OpenSpec reads require an enabled project and a supported CLI

Supporting servers SHALL advertise `openspec`. Authenticated reads SHALL live under the project's URL and inherit project access. A read SHALL be refused with `openspec_unavailable` when the project has not enabled OpenSpec support, and with the compatibility problem when the CLI check currently fails. The server SHALL re-check compatibility when its last check is stale.

#### Scenario: Disabled project

- **WHEN** a client reads OpenSpec state for a project that has not enabled it
- **THEN** the API returns `404 openspec_unavailable`

#### Scenario: Compatibility is re-checked

- **WHEN** the CLI changes to an unsupported version after the project was enabled and the server's last check is stale
- **THEN** a read returns `409 openspec_version_unsupported` with the reported version and the supported range

### Requirement: Change state is read from the project's OpenSpec files

A read SHALL report each active change with its name, last modification, artifact presence, and completed and total task counts, and for a known schema each artifact's workflow status, honoring a change's declared `skip_specs`. A change read SHALL include its artifacts, its tasks grouped with their completion, its delta spec capability paths and its declared metadata. Unknown files and keys SHALL be ignored.

#### Scenario: List active changes

- **WHEN** a client reads a project's OpenSpec state
- **THEN** it receives the active changes with their task counts and artifact presence, and none of the archived changes

#### Scenario: Read a change with its tasks

- **WHEN** a client reads a change that declares `skip_specs` and has two completed and one open checkbox item
- **THEN** the change reports its specs artifact as skipped, its tasks as two of three complete, and the task texts in document order

#### Scenario: Unknown schema

- **WHEN** a change declares a schema the server does not know
- **THEN** its files are reported without workflow status and the read succeeds

### Requirement: Tasks are checkbox list items

A task SHALL be a Markdown list item that carries a checkbox. After trimming whitespace inside the checkbox, only `x` or `X` SHALL mark a task complete; any other marker SHALL count as incomplete. A list item without a checkbox SHALL NOT count as a task, and a nested task item SHALL count like its parent.

#### Scenario: A list item without a checkbox

- **WHEN** a tasks file holds three checkbox items and one plain list item
- **THEN** the change reports three tasks

#### Scenario: Unfamiliar marker

- **WHEN** a tasks file holds one item marked `[x]` and one marked `[~]`
- **THEN** the change reports two tasks with one complete

#### Scenario: Empty and padded markers

- **WHEN** a tasks file contains list items marked `[]`, `[ x]`, and `[ X ]`
- **THEN** the change reports three tasks with two complete

### Requirement: Artifact contents and the archive are readable

A client SHALL be able to read the text of an artifact inside a change and to list and read archived changes in the same shape as active ones. An unknown change or file SHALL return `404` with `openspec_change_not_found` or `openspec_file_not_found`. Reads SHALL be bounded in size and SHALL NOT follow symbolic links out of the project's directory.

#### Scenario: Read an artifact

- **WHEN** a client reads a change's design artifact
- **THEN** it receives the file's current text

#### Scenario: Read the archive

- **WHEN** a client lists the archive and reads an archived change
- **THEN** it receives the archived names with their task counts and that change's artifacts and tasks

#### Scenario: Unknown change or file

- **WHEN** a client requests a change or a file that does not exist
- **THEN** the API returns `404` with `openspec_change_not_found` or `openspec_file_not_found`

#### Scenario: A symbolic link leaves the project

- **WHEN** an entry inside the project's OpenSpec directory is a symbolic link to a location outside the project
- **THEN** the read does not follow it and discloses no content from outside the project

### Requirement: Reads stay inside the project's own OpenSpec root

The server SHALL read OpenSpec data only from the project's own `openspec` directory. A store declaration, a global default or any other pointer to another location SHALL NOT redirect a read. Nested change directories and other unknown layout elements SHALL be reported or ignored without failing the read.

#### Scenario: A store declaration points elsewhere

- **WHEN** the project's OpenSpec configuration declares a store
- **THEN** reads still resolve inside the project's own directory

### Requirement: OpenSpec change events

The server SHALL record a durable `openspec.updated` event for the project when it observes that the project's OpenSpec data changed, after a turn tool call that wrote inside the project directory and when the project is enabled or disabled. The event SHALL carry the project and no OpenSpec data. A change made outside the server's own actions SHALL NOT be required to produce an event, and a later read SHALL return the current state.

#### Scenario: A turn writes into the project

- **WHEN** a turn's tool writes a file inside an enabled project's directory and its OpenSpec data changes
- **THEN** one `openspec.updated` event is recorded for the project and delivered to that session's open stream

#### Scenario: Enabling or disabling

- **WHEN** a participant enables or disables OpenSpec support for a project
- **THEN** one `openspec.updated` event is recorded for the project

#### Scenario: An external edit

- **WHEN** a project's OpenSpec files change outside any server action
- **THEN** no event is required and a later read returns the changed state

### Requirement: OpenSpec actions start turns in the current session

The panel SHALL start an OpenSpec action by submitting a turn in the current session that invokes the project's OpenSpec command template for that action. An action that starts a turn SHALL carry the agent-turn indicator. The state read SHALL report each action's availability and, when unavailable, the reason. The extension SHALL NOT add agent tools, prompts or Skills.

#### Scenario: Start an action

- **WHEN** a participant activates an available action for a change
- **THEN** the current session receives a turn invoking that action's command for that change, and the control shows the agent-turn indicator

#### Scenario: Unavailable action

- **WHEN** the project has no command template for an action, or execution is disabled
- **THEN** the action is reported unavailable with its reason and cannot be started

### Requirement: The session panel offers an OpenSpec tab

The session panel SHALL offer an OpenSpec tab for a session whose project enabled OpenSpec support, when the server advertises `session-panel` and `openspec` and the project has a directory. The tab SHALL show the changes in flight, a selected change with its artifacts and task checklist, the archive, the compatibility state and a manual refresh. A change SHALL have a session-scoped link that opens the session with the tab and that change selected.

#### Scenario: Tab availability

- **WHEN** a session has no project, its project has no directory or has not enabled OpenSpec support, or the server lacks `session-panel` or `openspec`
- **THEN** the OpenSpec tab is unavailable

#### Scenario: Open a change link in a fresh browser

- **WHEN** a copied change link is opened in a fresh browser view
- **THEN** the named session opens with the OpenSpec tab and that change selected, showing its current state

#### Scenario: Live update

- **WHEN** the panel receives an `openspec.updated` event for the session's project
- **THEN** the tab refreshes its OpenSpec reads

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
