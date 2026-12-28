## ADDED Requirements

### Requirement: Browse all project sessions

Sessions SHALL list the project's current sessions newest-updated first with cursor pagination, independently of sidebar loading, filtering and age limits. Rows SHALL link to the conversation and show its title, activity indicator, agent membership names, message count, last activity and existing session menu. The page SHALL offer New chat with this project selected when supported.

#### Scenario: Group conversation

- **WHEN** a session contains multiple agent memberships
- **THEN** the Agents column shows a comma-separated list of agent names in alphabetical order without the human participant
- **AND** each name links to the agent page when an agent ID is available
- **AND** narrow screens retain the names in a wrapping layout

#### Scenario: Browse older conversations

- **WHEN** the user selects Load more with an active sidebar search
- **THEN** the next project page appears without duplicates or unrelated sessions
- **AND** moving a row out of the project removes it from this list after confirmation by the server

#### Scenario: Empty or failed read

- **WHEN** the project has no sessions or listing fails
- **THEN** the UI distinguishes an empty list from a retryable failure and preserves previously loaded rows on a failed next page

### Requirement: Consistent icon actions

Board type and action icons SHALL use locally served Material Symbols Outlined. Icon-only controls SHALL provide accessible names, native title hints, visible focus and keyboard and touch operation. The existing Skills and system configuration edit pencils SHALL use the same edit symbol as the board.

#### Scenario: Recognize actions

- **WHEN** a user inspects the board controls
- **THEN** a play triangle starts launch setup, a document links to a conversation, a pencil changes type and overlapping sheets copy the link
- **AND** Take and Finish have distinct, labelled icons and no external font request is needed
- **AND** the add card, card menu, description toggle and available session links have visible icons before pointer hover

#### Scenario: Scan the board in the conversation panel

- **WHEN** the user opens the board or a card in the conversation panel
- **THEN** column and card headings have compact spacing, with the rename icon vertically centered on the column heading
- **AND** New card, Rename, Take, Finish, Copy link and Run use icons with accessible names and title hints
