## MODIFIED Requirements

### Requirement: Linked sessions on project cards

With task-session-links or legacy session summaries, a card SHALL show up to three document icons and a +N overflow for remaining sessions. Available icons SHALL link directly to conversations with title and localized association time in native and accessible hints. Running and waiting indicators SHALL match the sidebar. Unavailable sessions SHALL use disabled, muted icon buttons with native title and accessible hints. The board SHALL refresh activity while visible and on return.

#### Scenario: Identify the taker

- **WHEN** a card has a taker
- **THEN** the footer shows the taker icon before linked sessions and any overflow control
- **AND** human and agent takers have distinct icons with native title and accessible hints
- **AND** an agent hint uses the agent name when available and a generic agent label otherwise

#### Scenario: Many sessions

- **WHEN** five sessions are linked including an older session waiting for input
- **THEN** the three displayed slots prioritize waiting, then running, then other sessions and the card shows +2
- **AND** opening +2 reveals the complete linked conversations inline with their origins when supported, retaining access to separate newest-first launch history, unavailable entries and supported results

#### Scenario: No preview data

- **WHEN** the server supports runs without summaries
- **THEN** cards offer history on demand without fabricating counts or loading every card's history
- **AND** a known zero count shows no session icons

## ADDED Requirements

### Requirement: Take into chat from the compact board

The compact session board SHALL offer Take into chat as the leftmost card action in the current project's eligible chat, using a left-pointing version of the Take icon, a title and an accessible name. It SHALL work from card rows and details without opening the Run dialog. The full project board SHALL omit it.

#### Scenario: Bypass a draft

- **WHEN** the user activates Take into chat with text or attachments in the composer
- **THEN** only the card text is submitted and the draft survives success and failure
- **AND** the chat shows the accepted user message once and displays its response through the normal turn flow

#### Scenario: Unavailable action

- **WHEN** the server lacks support or the session is ineligible
- **THEN** no actionable shortcut or client-side combination of Take and Send is offered
- **AND** existing Take, Finish and Run semantics remain unchanged

### Requirement: Agent board links and guidance

Successful project_board_add and project_board_take SHALL record creation and take associations respectively with the invoking session. Existing board tool results containing cards SHALL include minimal linked session references under existing access rules. Bundled overview, creation and taking Skills SHALL explain origins, opaque session and card IDs, and how supported reads can resolve them.

#### Scenario: Follow planning context

- **WHEN** an agent inspects a board with a card created in one conversation and taken in another
- **THEN** the card includes both authorized session IDs and origins without transcripts or automatic context loading
- **AND** a repeated creation request adds no second origin

#### Scenario: Display provenance

- **WHEN** a user opens Linked sessions from either board view
- **THEN** each conversation appears once with its title and origin labels including Created here, Taken by agent, Taken into chat or Run as applicable
- **AND** the user can open available conversations regardless of how they became associated
