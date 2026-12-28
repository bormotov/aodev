## MODIFIED Requirements

### Requirement: Dedicated project board view and card links

The WebUI SHALL provide project-level activation and show an enabled board in the session panel's board tab for sessions of that project, with its columns, cards and takers. Users SHALL be able to rename columns and add, take and finish cards from that tab. A card SHALL have a shareable session-scoped link that opens the named session with the board tab and that card selected. The WebUI SHALL also offer a full Board tab on the project page independent of session-panel support.

#### Scenario: Follow a durable link

- **WHEN** a participant opens a copied card link in a fresh browser view after a column rename and card move
- **THEN** the named session opens with the board tab on that card and shows the project's current state under normal access checks

#### Scenario: Unsupported server

- **WHEN** the connected server omits the board capability
- **THEN** the Projects UI continues to work without board controls or board requests

### Requirement: Participant selection for one launch

Run SHALL start with current chat agents in order from the panel or an empty roster from the project. It SHALL allow additions and removals and preserve choices across type changes. For Ideas the picker SHALL require two to four members and offer an integer proposal limit of 1–10 per member, default three. Review SHALL require a holder and round limit in the picker. Debate SHALL offer a round limit of 1–10, default three, with two to four members. The card SHALL store no launch roster.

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

## ADDED Requirements

### Requirement: Full project board

The Board tab SHALL show all three columns side by side in workflow order with current labels, counts, rename controls and compact cards. The board SHALL scroll horizontally when needed. Users SHALL be able to create a card in Backlog, use allowed Take and Finish actions and, where supported, change type and invoke Run. The session panel SHALL keep its compact view and offer a link to the corresponding full board or card.

#### Scenario: First task

- **WHEN** a project with an enabled board has no sessions
- **THEN** its empty columns and creation action are usable without creating a conversation
- **AND** creating a task updates Backlog and its count

#### Scenario: Work from the board

- **WHEN** a user takes a backlog card and later finishes it
- **THEN** its column, taker and column counts reflect each accepted action
- **AND** only server-allowed transitions are offered, without drag and drop

### Requirement: Inline project cards

A project card SHALL show a type icon when known, title, up to three description lines initially and taker when present. Users SHALL expand long descriptions and launch history in place. Take or Finish and Run SHALL be direct icon actions when applicable. The menu SHALL offer Copy link and supported type editing. Viewing a task SHALL require no dialog, drawer or separate page.

#### Scenario: Share the project card

- **WHEN** a user follows a project card link after a move between columns
- **THEN** the project Board reveals and focuses that card in its current column without opening a session
- **AND** unavailable cards show an error with a route back to the board

#### Scenario: Launch eligibility

- **WHEN** a supported card lacks a nonblank description
- **THEN** Run is disabled with an explanation, preserving existing launch rules

### Requirement: Linked sessions on project cards

With session summaries, a card SHALL show up to three document icons and a +N overflow for remaining sessions. Available icons SHALL link directly to conversations with title and localized launch time in native and accessible hints. Running and waiting indicators SHALL match the sidebar. Unavailable sessions SHALL use disabled, muted icon buttons with native title and accessible hints. The board SHALL refresh activity while visible and on return.

#### Scenario: Identify the taker

- **WHEN** a card has a taker
- **THEN** the footer shows the taker icon before linked sessions and any overflow control
- **AND** human and agent takers have distinct icons with native title and accessible hints
- **AND** an agent hint uses the agent name when available and a generic agent label otherwise

#### Scenario: Many sessions

- **WHEN** five sessions are linked including an older session waiting for input
- **THEN** the three displayed slots prioritize waiting, then running, then other sessions and the card shows +2
- **AND** opening +2 reveals the complete newest-first launch history inline, including unavailable entries and supported results

#### Scenario: No preview data

- **WHEN** the server supports runs without summaries
- **THEN** cards offer history on demand without fabricating counts or loading every card's history
- **AND** a known zero count shows no session icons

### Requirement: Shared Run dialog

Both board views SHALL open the same modal launch form with the card identity, participant and role controls, supported scenario options, saved inputs, validation and error handling. Confirmation SHALL require a valid roster. Successful launch SHALL open the returned session. The card itself SHALL remain outside the dialog.

#### Scenario: Launch from a project

- **WHEN** a user opens Run with no current conversation
- **THEN** no agents are preselected and confirmation is disabled until the required choices are valid
- **AND** confirming once starts the selected task and navigates to its session

#### Scenario: Dismiss or retry

- **WHEN** a user cancels before submission or presses Escape in the idle dialog
- **THEN** the invoking board, scroll position and focus are restored without a launch
- **WHEN** a launch fails
- **THEN** the dialog retains editable choices and allows safe retry without duplicate work
