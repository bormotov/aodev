# Spec Delta

## MODIFIED Requirements

### Requirement: Compact conversation header

The conversation header SHALL use minimal vertical space for its title, message count, activity date, and actions. The actions control SHALL use compact sizing consistent with the reduced header.

#### Scenario: View a conversation header

- **WHEN** a user opens a conversation with identity and activity metadata
- **THEN** its title and available metadata remain readable in a compact header
- **AND** the actions control and badges do not inflate the header height

### Requirement: Conversation identity and details

The conversation header SHALL show the editable title or a muted dash, available participant names as chips, message count and last activity. It SHALL identify the configured agent by its session participant label when available, with the session's agent ID as fallback. Agent and project identities SHALL appear as chips without visible category prefixes, and the header SHALL NOT show a session backend badge. Its menu SHALL offer Rename, Copy session ID, Details and Delete. Details SHALL show the session ID with a copy action, creation and last-activity timestamps, and available participant and current resolved agent configuration data.

#### Scenario: Rename and inspect a conversation

- **WHEN** the user activates the title or chooses Rename from the header menu
- **THEN** the title becomes editable in place and a successful save updates both header and list

#### Scenario: Open conversation details

- **WHEN** the user opens Details from the header menu
- **THEN** a popover shows the session ID, full timestamps and any available current backend, model setting, system prompt, maximum steps and participant information
- **AND** it shows the configured agent's ID when supplied

#### Scenario: Identify the configured agent among participants

- **WHEN** the session names multiple participants and supplies an agent ID
- **THEN** the header identifies the agent by the label of the agent participant with that ID, or by the ID if the label is absent

#### Scenario: Read header identities without category labels

- **WHEN** the header shows an agent and a project
- **THEN** each chip shows only its name without an "Agent" or "Project" prefix
- **AND** the header does not show a backend badge

#### Scenario: An agent changes after a conversation starts

- **WHEN** a user opens or refreshes an existing session after its agent is edited or archived
- **THEN** the session still identifies the configured agent and Details shows its current resolved configuration and attached Skills
- **AND** the next turn uses that current configuration

#### Scenario: Participant data unavailable

- **WHEN** the API supplies configuration without participant identity
- **THEN** the UI omits participant names and uses a generic composer placeholder

#### Scenario: Delete from the header

- **WHEN** the user selects Delete in the header and confirms
- **THEN** successful deletion removes the session from the list and navigates away from its route

#### Scenario: Configuration changes while a turn is running

- **WHEN** an agent is edited while a turn is running and the session details are refreshed
- **THEN** the details show the current agent values
- **AND** the running turn remains unaffected

### Requirement: Show a session's project

The conversation header SHALL show the current project name when the session has a project and the name is available, as a chip without a visible "Project" prefix and with "Project" as its tooltip title. When the project's Kanban board is enabled and the server supports boards, the header SHALL offer a board link beside the project name. A failed project lookup SHALL leave the transcript and composer usable, and projectless or legacy sessions SHALL remain usable.

#### Scenario: Open a session after a project rename

- **WHEN** a session has a project and the API returns its renamed record
- **THEN** the header shows the current name and the session retains its project association

#### Scenario: The project cannot be resolved

- **WHEN** the session identifies a project but the UI cannot resolve its name
- **THEN** the header indicates that project information is unavailable and the user can continue the session

#### Scenario: Identify the project without a label

- **WHEN** the header shows a resolved project name
- **THEN** it omits a visible "Project" prefix
- **AND** the project name reveals "Project" as its tooltip title

#### Scenario: Open the project board from the header

- **WHEN** a session's project has its Kanban board enabled and the server supports boards
- **THEN** the header shows a board icon link after the project name
- **AND** activating it opens that project's board view

#### Scenario: The project board is unavailable

- **WHEN** the project's board is disabled or the server does not support boards
- **THEN** the header shows no board link
- **AND** the project name remains visible
