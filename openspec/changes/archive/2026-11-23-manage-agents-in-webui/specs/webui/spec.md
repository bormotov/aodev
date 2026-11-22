# WebUI Spec Delta

## ADDED Requirements

### Requirement: Browse and manage agents
On servers advertising `agents`, the Agents screen SHALL list active and archived records with cursor pagination. It SHALL show each record's name, backend, model or backend default, and archive status. Users SHALL be able to create agents and edit active agents through labelled forms for name, backend, model binding, system prompt, and maximum steps.

#### Scenario: Browse multiple pages
- **WHEN** the list spans multiple pages
- **THEN** users can load subsequent pages, including archived records, without duplicating records

#### Scenario: Create an agent
- **WHEN** a user submits valid settings with a configured backend
- **THEN** the saved agent appears in the list and becomes selectable in New chat

#### Scenario: Edit an agent's backend and model
- **WHEN** a user switches backends or switches an explicit model to the backend default
- **THEN** the form offers the resulting backend's configured model when available and the backend-default option
- **AND** the saved agent reflects the chosen backend and model setting

#### Scenario: Save is rejected
- **WHEN** a save fails because of validation or an active name conflict
- **THEN** the form retains the entered values and displays the API problem so the user can correct them

### Requirement: Archive an agent
The Agents screen SHALL ask for confirmation before archiving an active agent, explaining the effect on new and existing conversations. Archived agents SHALL remain visible as read-only records and SHALL be excluded from New chat.

#### Scenario: Confirm archival
- **WHEN** the user confirms and the API successfully archives an agent
- **THEN** the row shows the archived state and the agent is no longer selectable for new conversations
- **AND** existing conversations using that agent remain accessible

#### Scenario: Cancel or fail to archive
- **WHEN** the user cancels or the archive request fails
- **THEN** the UI does not mark the row archived based on that action
- **AND** a request failure is displayed to the user

### Requirement: Handle servers without agent support
The WebUI SHALL use the advertised `agents` capability to determine availability of agent management and new-chat creation. On compatible servers without it, both routes SHALL explain that the feature is unavailable and SHALL issue neither agent API calls nor session creation requests. Existing sessions SHALL remain accessible.

#### Scenario: Open a feature on a server without agents
- **WHEN** a user opens Agents or New chat on a compatible server that does not advertise `agents`
- **THEN** the page explains the missing support and offers no creation or editing controls
- **AND** the user can still open existing conversations

## MODIFIED Requirements

### Requirement: Browse and manage sessions
The UI SHALL list sessions newest-updated first with cursor-based load more. Rows SHALL be two-line navigation links showing title or a muted dash, last activity, message count and running state, with participant names when available. New chat SHALL let users select an active agent and submit only its `agent_id` to create a session. The UI SHALL support renaming in the header and confirmed deletion from either menu.

#### Scenario: Open a session by link
- **WHEN** a user opens a hash URL for a session
- **THEN** the UI opens that session without server-side route rewriting

#### Scenario: Read compact session rows
- **WHEN** a row has an empty title and one message
- **THEN** it displays a muted dash with an accessible fallback name, “1 message”, and its last activity
- **AND** session IDs and backend IDs are absent from row text

#### Scenario: Start a conversation with an agent
- **WHEN** a user selects an active agent from the available agent pages and submits New chat
- **THEN** the WebUI posts its ID as `agent_id` without inline backend, model, prompt, or maximum steps
- **AND** it opens the returned session and remembers the agent after success

#### Scenario: No active agents
- **WHEN** agent loading completes and there are no active agents
- **THEN** New chat disables submission and links to Agents to create one

#### Scenario: The selected agent becomes unavailable
- **WHEN** creation returns `agent_archived` or `agent_not_found`
- **THEN** New chat shows the failure, refreshes the list, and clears the rejected selection so the user can choose another agent

#### Scenario: Delete a session from the list
- **WHEN** a user hovers over a row, focuses within it by keyboard, or uses touch
- **THEN** the row overflow trigger is available and exposes Delete with confirmation
- **AND** the row exposes no inline Rename or Delete action

#### Scenario: Delete an active session
- **WHEN** deletion returns `409 session_busy`
- **THEN** the UI explains that the session has a running turn

### Requirement: Conversation identity and details
The conversation header SHALL show the editable title or a muted dash, available participant names as chips, the available session backend, message count and last activity. It SHALL identify the configured agent by its session participant label when available, with the session's agent ID as fallback. Its menu SHALL offer Rename, Copy session ID, Details and Delete. Details SHALL show the session ID with a copy action, creation and last-activity timestamps, and available participant and captured configuration data.

#### Scenario: Rename and inspect a conversation
- **WHEN** the user activates the title or chooses Rename from the header menu
- **THEN** the title becomes editable in place and a successful save updates both header and list

#### Scenario: Open conversation details
- **WHEN** the user opens Details from the header menu
- **THEN** a popover shows the session ID, full timestamps and any available backend, model setting, system prompt, maximum steps and participant information
- **AND** it shows the configured agent's ID when supplied

#### Scenario: Identify the configured agent among participants
- **WHEN** the session names multiple participants and supplies an agent ID
- **THEN** the header identifies the agent by the label of the agent participant with that ID, or by the ID if the label is absent

#### Scenario: An agent changes after a conversation starts
- **WHEN** a user opens an existing session after its agent is edited or archived
- **THEN** the session still identifies the configured agent and Details shows the session's captured configuration

#### Scenario: Participant data unavailable
- **WHEN** the API supplies configuration without participant identity
- **THEN** the UI omits participant names and uses a generic composer placeholder

#### Scenario: Delete from the header
- **WHEN** the user selects Delete in the header and confirms
- **THEN** successful deletion removes the session from the list and navigates away from its route
