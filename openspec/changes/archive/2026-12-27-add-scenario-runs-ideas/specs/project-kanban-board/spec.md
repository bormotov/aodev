# Spec Delta

## MODIFIED Requirements

### Requirement: Card task type

Supporting boards SHALL expose a card's task type (`task`, `bug`, `feature`, `improvement`, plus `ideas` with `scenario-runs-ideas`). Users SHALL be able to specify type at creation and edit the type in any column. These edits SHALL preserve the card's identity, column, taker, existing sessions and history.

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

The server SHALL select launch behavior in code from the current card type. All four initial types SHALL use the same chat flow. For those four types, one confirmed agent SHALL start a regular chat and two to four SHALL start a group chat. Ideas SHALL start the fixed scenario with two to four confirmed memberships. The system SHALL neither persist a separate run mode nor accept one from clients.

#### Scenario: Ideas needs a group

- **WHEN** a user attempts to launch Ideas with one agent
- **THEN** confirmation is disabled and a direct request fails without side effects

#### Scenario: Same behavior across initial types

- **WHEN** a user launches each of `task`, `bug`, `feature` and `improvement` first with one agent and then with two
- **THEN** each type produces a regular chat followed by a group chat without a mode selection

#### Scenario: Outside membership bounds

- **WHEN** the selection contains zero or more than four agents
- **THEN** the UI prevents confirmation and the server rejects the launch without creating a session or history entry

### Requirement: Participant selection for one launch

Run in the Board tab SHALL open an editable selection initialized from the current chat's agent memberships in order. Users SHALL be able to add or remove agents. The picker SHALL preserve manual choices when the card type changes during review. For Ideas the picker SHALL require two to four members and offer an integer proposal limit of 1–10 per member, default three. The card SHALL store no launch roster.

#### Scenario: Start from a single-agent session

- **WHEN** a user opens Run for a regular task from a chat with one eligible agent
- **THEN** the user can confirm with that agent alone or add another agent to start a group chat

#### Scenario: Start from a group

- **WHEN** a user opens Run for a regular task from a three-agent group, removes two members and confirms
- **THEN** a regular chat opens with the remaining agent and the source group is unchanged

#### Scenario: Abandon or repeat a launch

- **WHEN** a user cancels or completes a launch and opens Run on the same card from a different session
- **THEN** the new picker starts with that session's agents regardless of previous selections
- **AND** cancellation created no session or run

### Requirement: User-initiated card run

Only an explicit human start SHALL create a run. The server SHALL validate the enabled board, project access, nonblank description, current task type and eligible memberships. Each accepted start SHALL create a fresh session in the card's project, establish the confirmed memberships and submit the description unchanged as the first user message under the launch type's turn rules. Starting SHALL leave the board workflow unchanged.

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

Each accepted launch SHALL add one durable link to its session with the task type at creation. Users SHALL be able to open earlier chats from the card and launch again while a previous session is active. Later type edits SHALL apply only to subsequent launches. Ideas history SHALL expose status and the completed result reference independently of chat availability. History SHALL survive restart and board disablement followed by re-enablement.

#### Scenario: Concurrent work across edits

- **WHEN** a user starts a bug with one agent, changes the card to a feature and starts again with two agents before the first answer completes
- **THEN** history links to two distinct sessions recording bug and feature respectively
- **AND** both sessions keep their original participants and continue independently

#### Scenario: Deleted chat

- **WHEN** a linked session is deleted
- **THEN** its history entry retains the original type and shows the chat as unavailable

## ADDED Requirements

### Requirement: Scenario launch compatibility
Servers SHALL advertise `scenario-runs-ideas` only alongside `project-board-runs`. Clients SHALL gate Ideas, limit and attachment controls and requests on support. The server SHALL reject invalid limits and limits on ordinary runs. The effective limit and optional result reference SHALL participate in launch replay comparison.

#### Scenario: Changed configuration on retry
- **WHEN** a client repeats an accepted launch ID with a different limit or input document
- **THEN** the server returns 409 project_board_run_conflict without starting more work

#### Scenario: Older server
- **WHEN** only project-board-runs is advertised
- **THEN** the original four types and launch payloads remain available without scenario requests

### Requirement: Attach a saved project result
Users SHALL be able to browse completed documents across the enabled project board and explicitly attach one to any later card run in that project. The server SHALL validate access and snapshot the document as separate input without changing the first message or card. Documents SHALL survive source chat deletion and be removed with the project.

#### Scenario: Cross-card reuse
- **WHEN** a user attaches an Ideas result from another card to a bug run after deleting the original chat
- **THEN** the new participants receive the saved result alongside the unchanged bug description and no source transcript

#### Scenario: Unavailable input
- **WHEN** a launch references a missing, incomplete, inaccessible or foreign project result
- **THEN** it fails without disclosing the source or creating any session, turn, run or board event
