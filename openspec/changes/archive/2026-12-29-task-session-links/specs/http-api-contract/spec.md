## ADDED Requirements

### Requirement: Bidirectional task link reads

Servers advertising `task-session-links` SHALL support projects and project-kanban-board. Authorized session detail and list entries SHALL expose task_link_count and up to three linked_tasks. Board and card reads SHALL expose linked_session_count and up to three linked_sessions. These fields SHALL count distinct endpoints across all origins. Existing session_count, recent_sessions and card run history SHALL retain launch-only semantics.

#### Scenario: Preview ordering

- **WHEN** more than three endpoints exist
- **THEN** tasks are ordered by newest origin first, breaking ties by ascending card ID
- **AND** sessions prioritize waiting, then running, then remaining, using latest association time descending and session ID ascending within each tier

#### Scenario: Stable references

- **WHEN** a client reads links after a move
- **THEN** available task references contain canonical card_id, original project_id, title, supported type, column identity, current label, latest association time and origins
- **AND** session references include session_id, availability, latest association time and origins, with title and current activity only when available

### Requirement: Complete linked resources

Supporting servers SHALL expose authenticated cursor-paged GET operations at `/v1/sessions/{session_id}/tasks` and `/v1/workspaces/{workspace_id}/projects/{project_id}/board/cards/{card_id}/sessions`. Pages SHALL return items in preview order with all per-pair events including event_id, origin, created_at and nullable message_id. Reads SHALL use existing independent access and availability checks.

#### Scenario: Historical link with several origins

- **WHEN** a session created and took the same task before leaving its project
- **THEN** both reads still identify one pair with both events, with no requirement that the current session belong to the owning project
- **AND** unavailable resources disclose no inaccessible titles, activity or message details

### Requirement: Resolve historical card addresses

Authenticated GET `/v1/workspaces/{workspace_id}/board-cards/{card_id}` SHALL resolve a globally identified card to its owning project_id and canonical card_id under existing access rules without consulting the chat's current project. Missing, disabled, inaccessible or ambiguous legacy IDs SHALL yield 404 without revealing candidates.

#### Scenario: Old session URL

- **WHEN** an old panel address identifies an accessible card uniquely after a chat move
- **THEN** resolving the address returns the original project and card even if the chat has no current project

### Requirement: Admit Take into chat

Supporting servers SHALL accept authenticated POST to `/v1/workspaces/{workspace_id}/projects/{project_id}/board/cards/{card_id}/take-into-chat` with only required session_id and request_id and optional recipient_ids. The session MUST currently belong to that project. The server SHALL admit literal input from the current card under normal chat rules and return 202 with turn and input message identity. Only a human request SHALL initiate this operation.

#### Scenario: Retry a lost response

- **WHEN** the same user retries the same session-scoped request_id and input
- **THEN** the server returns the original admission without a second message, transition, title change or link event
- **AND** a changed target or recipient selection under that key returns 409 task_chat_request_conflict

#### Scenario: Reject invalid admission

- **WHEN** input is malformed, the board or endpoints are unavailable, membership mismatches or work blocks admission
- **THEN** strict validation yields 400, missing or inaccessible resources use existing 404 responses, and membership or busy conflicts use 409 Problems without partial effects

#### Scenario: Legacy server

- **WHEN** the capability is absent
- **THEN** older representations and existing run operations remain valid and clients issue no new requests
