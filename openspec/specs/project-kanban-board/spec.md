# Project kanban board Specification

## Purpose

Give project participants and agents a durable shared view of tasks and the actions available at each stage of work.

## Requirements

### Requirement: Project board lifecycle

Each project SHALL support one optional board independent of its directory. New and upgraded projects SHALL start with the board disabled. Disabling SHALL suspend board reads and writes and preserve all board data. Successful project deletion SHALL remove its board.

#### Scenario: Enable for the first time

- **WHEN** a participant enables the board on a directoryless project for the first time
- **THEN** it contains three empty columns ordered Backlog, In progress, Done

#### Scenario: Resume a board

- **WHEN** a populated board is disabled, the server restarts and the board is enabled again
- **THEN** the same column IDs and labels, cards, card IDs, states and takers are available

### Requirement: Card identity and workflow

Each card SHALL have an opaque stable ID, a nonblank title, optional description and current column. Creating a card SHALL place it in Backlog. Taking it SHALL move it to In progress and record the initiating actor for display. Finishing SHALL move it from In progress to Done. Board participants SHALL be able to finish another actor's card.

#### Scenario: Shared work

- **WHEN** an agent takes a backlog card and another participant finishes it
- **THEN** the card retains its ID, shows its original taker and appears in Done

#### Scenario: Unsupported move

- **WHEN** a participant requests completion directly from Backlog or a return from In progress to Backlog
- **THEN** the request fails and the card retains its previous state

#### Scenario: Retry a card creation

- **WHEN** a caller repeats the same creation request with the same creation identifier in a project
- **THEN** it receives the original card ID, while distinct creations may share a title

### Requirement: Column labels and workflow description

Participants SHALL be able to rename each required column to a nonblank label. The board SHALL expose ordered stable column IDs, current labels and allowed transitions independently of the labels.

#### Scenario: Rename a populated column

- **WHEN** In progress is renamed to Building
- **THEN** its ID, cards and allowed moves are preserved and board reads show Building

### Requirement: Project-scoped HTTP access

Supporting servers SHALL advertise `project-kanban-board` and expose authenticated project-scoped board configuration, board and card reads, column renaming, card creation, taking and completion. Board operations SHALL inherit project access. All card reads and mutations SHALL verify project membership and board availability.

#### Scenario: Wrong project or disabled board

- **WHEN** a caller presents a card ID under another project or reads or mutates a card on a disabled board
- **THEN** no card data is disclosed or changed

### Requirement: Project-bound agent tools and guidance

Eligible tool-capable turns with an enabled project board SHALL offer tools to inspect it, add a card, take it and finish it. With the bundled guides installed, such turns SHALL offer four on-demand Skills covering board purpose and workflow, adding, taking and finishing. Effective guidance SHALL make the active board's current labels and allowed moves available to the agent.

#### Scenario: Load guidance after a rename

- **WHEN** an agent loads the board guide for a project whose In progress column was renamed
- **THEN** the guide and its referenced board context identify the renamed destination and the allowed next move using the same workflow as the tools

#### Scenario: Ineligible turn

- **WHEN** a turn has no stored project, belongs to a project with the board off, or runs with tools disabled
- **THEN** it receives no board tools or automatic board Skill offers

### Requirement: Dedicated project board view and card links

The WebUI SHALL provide project-level activation and show an enabled board in the session panel's board tab for sessions of that project, with its columns, cards and takers. Users SHALL be able to rename columns and add, take and finish cards from that tab. A card SHALL have a shareable session-scoped link that opens the named session with the board tab and that card selected. The WebUI SHALL NOT offer a separate project board page.

#### Scenario: Follow a durable link

- **WHEN** a participant opens a copied card link in a fresh browser view after a column rename and card move
- **THEN** the named session opens with the board tab on that card and shows the project's current state under normal access checks

#### Scenario: Unsupported server

- **WHEN** the connected server omits the board capability
- **THEN** the Projects UI continues to work without board controls or board requests

### Requirement: Board change events

Every successful board mutation SHALL record one durable `board.updated` event for the board's project in the same transaction as the mutation. Card creation, taking and finishing, column renaming, and board enabling or disabling SHALL each record an event. The event SHALL identify the project and SHALL NOT carry card or column data.

#### Scenario: A board tool changes the board

- **WHEN** a turn's board tool creates, takes or finishes a card, or renames a column
- **THEN** one `board.updated` event is recorded for the project and delivered to that session's open stream

#### Scenario: A rejected mutation records nothing

- **WHEN** a board mutation is rejected
- **THEN** no event is recorded

#### Scenario: Enabling and disabling the board

- **WHEN** a participant enables or disables the board
- **THEN** one `board.updated` event is recorded for the project
