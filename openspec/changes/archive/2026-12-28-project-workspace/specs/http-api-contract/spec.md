## ADDED Requirements

### Requirement: Linked session summaries on board reads

Servers advertising `project-board-session-summaries` SHALL also advertise `project-board-runs`. For authorized enabled boards, getProjectBoard cards and getProjectBoardCard SHALL include `session_count` and `recent_sessions`. Count distinct sessions from the card's launch history, including unavailable ones. Return up to three summaries, using the latest launch per session. Existing mutation payloads and history ordering SHALL remain compatible.

#### Scenario: Select three sessions

- **WHEN** a card has more than three linked sessions
- **THEN** the server orders available waiting sessions first, other available active sessions next and all remaining entries last
- **AND** within each group it orders by descending launch created_at then ascending session_id and returns the first three with the total count

#### Scenario: No launches

- **WHEN** a supporting server returns a card without launch history
- **THEN** session_count is zero and recent_sessions is empty

#### Scenario: Older implementation

- **WHEN** the server lacks the summary capability
- **THEN** existing board reads remain valid without the additional fields and clients can still request supported history

### Requirement: Current linked session metadata

With `project-board-session-summaries`, summaries SHALL include session_id, launch created_at and available. Available summaries and available listProjectBoardCardRuns items SHALL include the current session title and nullable active_turn_id, plus waiting_for_user when user-input is supported. Existing project and session access checks SHALL apply independently. Unavailable entries SHALL omit these new session details.

#### Scenario: Update a linked conversation

- **WHEN** a linked session is renamed or changes activity
- **THEN** the next board, card and history reads reflect its current state without changing the launch timestamp or scenario status semantics

#### Scenario: Historical association

- **WHEN** a launch session moves to another project
- **THEN** the source card retains its launch association and exposes current metadata only while the caller retains access to that session
- **AND** the move creates no launch in the destination project

#### Scenario: Unavailable session

- **WHEN** the linked conversation has been deleted or is inaccessible
- **THEN** the history and any returned summary report available false without title, active_turn_id or waiting_for_user
