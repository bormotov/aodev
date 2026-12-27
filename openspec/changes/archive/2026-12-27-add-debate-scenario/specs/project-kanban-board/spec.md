# Spec Delta

## MODIFIED Requirements

### Requirement: Card task type

Supporting boards SHALL expose a card's task type (`task`, `bug`, `feature`, `improvement`, plus `ideas` with `scenario-runs-ideas`, `review` with `scenario-runs-review` and `debate` with `scenario-runs-debate`). Users SHALL be able to specify type at creation and edit the type in any column. These edits SHALL preserve the card's identity, column, taker, existing sessions and history.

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

The server SHALL select launch behavior in code from the current card type. All four initial types SHALL use the same chat flow. For those four types, one confirmed agent SHALL start a regular chat and two to four SHALL start a group chat. Ideas, Review and Debate SHALL each start their fixed scenario with two to four confirmed memberships. The system SHALL neither persist a separate run mode nor accept one from clients.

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

Board Run SHALL start with current chat agents in order, allow additions and removals and preserve choices across type changes. For Ideas the picker SHALL require two to four members and offer an integer proposal limit of 1–10 per member, default three. Review SHALL require a holder and round limit in the picker. Debate SHALL offer a round limit of 1–10, default three, with two to four members. The card SHALL store no launch roster.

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

#### Scenario: Holder removed
- **WHEN** the user removes the selected holder from the Review roster
- **THEN** confirmation stays disabled until a remaining member is selected as holder

### Requirement: Durable card run history

Each accepted launch SHALL add one durable link to its session with the task type at creation. Users SHALL be able to open earlier chats from the card and launch again while a previous session is active. Later type edits SHALL apply only to subsequent launches. Ideas, Review and Debate history SHALL expose status and the completed result reference independently of chat availability. History SHALL survive restart and board disablement followed by re-enablement.

#### Scenario: Concurrent work across edits

- **WHEN** a user starts a bug with one agent, changes the card to a feature and starts again with two agents before the first answer completes
- **THEN** history links to two distinct sessions recording bug and feature respectively
- **AND** both sessions keep their original participants and continue independently

#### Scenario: Deleted chat

- **WHEN** a linked session is deleted
- **THEN** its history entry retains the original type and shows the chat as unavailable

## ADDED Requirements

### Requirement: Debate launch compatibility
Servers SHALL advertise `scenario-runs-debate` only with `project-board-runs` and `scenario-runs-ideas`. Clients SHALL gate Debate controls and requests on this capability independently of Review. Debate SHALL accept an optional project reference and integer `max_rounds` from 1 to 10, default 3. Replay SHALL compare the effective limit and reference. Debate MUST reject holder and proposal settings.

#### Scenario: Ideas alone
- **WHEN** a server supports Ideas without Debate
- **THEN** the client offers Ideas and omits Debate

#### Scenario: Invalid launch
- **WHEN** a Debate launch specifies one participant, a holder, a proposal limit or an invalid round limit
- **THEN** no session, turn, history entry or board event is created and the request fails

#### Scenario: Replay
- **WHEN** the same launch is retried with explicit three after omitting the limit
- **THEN** the same session returns and changing the limit to four instead returns 409 project_board_run_conflict

#### Scenario: Reuse after deletion
- **WHEN** a completed Debate chat is deleted
- **THEN** its result remains readable from history and attachable to a later project run
