# Project kanban board

## MODIFIED Requirements

### Requirement: Dedicated project board view and card links

The WebUI SHALL provide project-level activation and show an enabled board in the session panel's board tab for sessions of that project, with its columns, cards and takers. Users SHALL be able to rename columns and add, take and finish cards from that tab. A card SHALL have a shareable session-scoped link that opens the named session with the board tab and that card selected. The WebUI SHALL NOT offer a separate project board page.

#### Scenario: Follow a durable link

- **WHEN** a participant opens a copied card link in a fresh browser view after a column rename and card move
- **THEN** the named session opens with the board tab on that card and shows the project's current state under normal access checks

#### Scenario: Unsupported server

- **WHEN** the connected server omits the board capability
- **THEN** the Projects UI continues to work without board controls or board requests

## ADDED Requirements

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
