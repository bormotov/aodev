# Spec Delta

## ADDED Requirements

### Requirement: Card task type
Supporting boards SHALL expose a card's task type (`task`, `bug`, `feature`, `improvement`). Users SHALL be able to specify type at creation and edit the type in any column. These edits SHALL preserve the card's identity, column, taker, existing sessions and history.

#### Scenario: Upgrade or omit the type
- **WHEN** an existing card is upgraded or a caller creates a card without a type
- **THEN** its type is `task` and history is empty

#### Scenario: Classify and reclassify
- **WHEN** a user starts a bug and changes its type to improvement while the session is active
- **THEN** the card shows improvement, and the active session continues unchanged

#### Scenario: Retry creation after an edit
- **WHEN** the original creation request is repeated after reclassification
- **THEN** the existing card is returned with its current type and no duplicate is created

#### Scenario: Invalid task type
- **WHEN** a caller supplies an unknown type
- **THEN** the request fails without changing the board

### Requirement: Launch behavior by task type
The server SHALL select launch behavior in code from the current card type. All four initial types SHALL use the same chat flow. One confirmed agent SHALL start a regular chat and two to four SHALL start a group chat. The system SHALL neither persist a separate run mode nor accept one from clients.

#### Scenario: Same behavior across initial types
- **WHEN** a user launches each of `task`, `bug`, `feature` and `improvement` first with one agent and then with two
- **THEN** each type produces a regular chat followed by a group chat without a mode selection

#### Scenario: Outside membership bounds
- **WHEN** the selection contains zero or more than four agents
- **THEN** the UI prevents confirmation and the server rejects the launch without creating a session or history entry

### Requirement: Participant selection for one launch
Run in the Board tab SHALL open an editable selection initialized from the current chat's agent memberships in order. Users SHALL be able to add or remove agents. The picker SHALL preserve manual choices when the card type changes during review. The card SHALL store no launch roster.

#### Scenario: Start from a single-agent session
- **WHEN** a user opens Run from a chat with one eligible agent
- **THEN** the user can confirm with that agent alone or add another agent to start a group chat

#### Scenario: Start from a group
- **WHEN** a user opens Run from a three-agent group, removes two members and confirms
- **THEN** a regular chat opens with the remaining agent and the source group is unchanged

#### Scenario: Abandon or repeat a launch
- **WHEN** a user cancels or completes a launch and opens Run on the same card from a different session
- **THEN** the new picker starts with that session's agents regardless of previous selections
- **AND** cancellation created no session or run

### Requirement: User-initiated card run
Only an explicit human start SHALL create a run. The server SHALL validate the enabled board, project access, nonblank description, current task type and eligible memberships. Each accepted start SHALL create a fresh session in the card's project, establish the confirmed memberships and submit the description unchanged as the first user message under normal turn rules. Starting SHALL leave the board workflow unchanged.

#### Scenario: Confirm a launch
- **WHEN** a user confirms a valid group launch
- **THEN** the new chat opens with the confirmed group and one shared initial user message containing the description
- **AND** the source chat retains its membership and transcript

#### Scenario: Missing description
- **WHEN** a description is absent, empty or whitespace only
- **THEN** the UI explains why launch is unavailable and the server rejects a direct start without substituting the title

#### Scenario: Unauthorized or invalid attempt
- **WHEN** an agent attempts a run, a board is disabled, the project is wrong or the roster is invalid
- **THEN** no session, message, history entry or board event is created
- **AND** agents have no board tool to start runs

### Requirement: Durable card run history
Each accepted launch SHALL add one durable link to its session with the task type at creation. Users SHALL be able to open earlier chats from the card and launch again while a previous session is active. Later type edits SHALL apply only to subsequent launches. History SHALL survive restart and board disablement followed by re-enablement.

#### Scenario: Concurrent work across edits
- **WHEN** a user starts a bug with one agent, changes the card to a feature and starts again with two agents before the first answer completes
- **THEN** history links to two distinct sessions recording bug and feature respectively
- **AND** both sessions keep their original participants and continue independently

#### Scenario: Deleted chat
- **WHEN** a linked session is deleted
- **THEN** its history entry retains the original type and shows the chat as unavailable

### Requirement: Compatible board run operations
Supporting servers SHALL advertise `project-board-runs` and expose project-scoped card edits, run creation and history through HTTP. Each successful edit or new launch SHALL record one durable `board.updated` event. Retrying the same launch identifier and input SHALL return the original result without repeating any side effects.

#### Scenario: Lost response
- **WHEN** a client retries an accepted launch after losing the response
- **THEN** it receives the same session reference with no extra message, run or event

#### Scenario: Older server
- **WHEN** the capability is absent
- **THEN** the WebUI keeps existing board actions available and omits new fields, controls and requests
