# Spec Delta

## MODIFIED Requirements

### Requirement: Message listing is ascending and cursor-paginated
`listMessages` SHALL return the session's visible messages in ascending sequence order, applying the contract's visibility rule before the page limit and next-cursor calculation. Each returned message MUST carry a stable id, its role, its content and a creation timestamp.

#### Scenario: Ascending page
- **WHEN** a session has several messages and `listMessages` is invoked
- **THEN** messages are ordered oldest first
- **AND** `next_cursor` is null on the last page

#### Scenario: Messages remain readable after the turn ends
- **WHEN** a turn has finished and its event stream is gone
- **THEN** its visible messages are still returned by `listMessages`

#### Scenario: Hidden records occur between visible messages
- **WHEN** a session has two visible messages separated by hidden assistant records and the client requests pages with a limit of one
- **THEN** following the first page's cursor returns the second visible message with its original ID
- **AND** hidden records consume no page slots

#### Scenario: Only hidden records follow the last visible message
- **WHEN** the page reaches the last visible message and only hidden assistant records follow it
- **THEN** the server returns a null `next_cursor`
