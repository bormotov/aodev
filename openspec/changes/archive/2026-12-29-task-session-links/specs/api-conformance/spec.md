## ADDED Requirements

### Requirement: Verify task session links over HTTP

The HTTP-only suite SHALL gate link checks on task-session-links and use the active workspace. It SHALL validate summaries, pages, literal admission, retries, title behavior and Problem responses against the contract. Checks for moves, runs, agent calls and group chat SHALL use appropriate supported fixtures.

#### Scenario: Origins and movement

- **WHEN** a conversation creates and takes tasks, launches are added, and the conversation moves from A to B and then to No project
- **THEN** the suite follows both HTTP directions after each step, checks canonical IDs and original ownership, verifies unique pairs with complete events across pages, and confirms launch-only history and old preview counts
- **AND** new submissions against an old project are rejected without losing historical reads

#### Scenario: Literal input and replay

- **WHEN** the suite submits a card containing a slash command and mentions, retries after acceptance and then deliberately submits again with a fresh request ID
- **THEN** it verifies literal messages, normal recipients, two origin events on one pair, one backlog take and no command dispatch or extra launch
- **AND** conflicting retries, busy chats and malformed requests leave persisted state unchanged

#### Scenario: Title and transition rules

- **WHEN** the suite exercises untitled, renamed and explicitly cleared chats with backlog, active and completed cards
- **THEN** it checks first-link naming, preserved user choices, unchanged existing takers and stable session IDs after task edits

#### Scenario: Backward compatibility

- **WHEN** the capability is missing
- **THEN** existing project, session and run tests continue without requiring link fields
