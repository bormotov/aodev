## MODIFIED Requirements

### Requirement: Admit Take into chat

Servers with task-session-links SHALL accept authenticated POST to the card take-into-chat route at v2 with task-result-history and v1 otherwise with only required session_id and request_id and optional recipient_ids. The session MUST currently belong to that project. The server SHALL admit literal input from the current card under normal chat rules and return 202 with turn and input message identity. Only a human request SHALL initiate this operation.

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

## ADDED Requirements

### Requirement: Negotiate versioned board workflow

Servers advertising `task-result-history` SHALL support project-kanban-board and expose authenticated v2 POST actions under /v2/workspaces/{workspace_id}/projects/{project_id}/board/cards/{card_id} for take and finish, plus runs with project-board-runs and take-into-chat with task-session-links. Other board operations SHALL keep their existing paths. Requests SHALL reject unknown fields.

#### Scenario: Version selection

- **WHEN** a supporting server receives an authorized POST to a superseded v1 workflow route
- **THEN** it returns 410 board_workflow_version_retired with the replacement path and makes no change
- **AND** clients on servers without task-result-history keep existing v1 behavior and send no history requests

### Requirement: Start and finish contracts

Take SHALL require request_id. Finish SHALL require request_id, worker_id and nonblank summary and record completed. Both SHALL return 200 with the updated card and the admitted worker or saved result respectively. Runs and Take into chat SHALL retain their existing strict request shapes, replay keys, admission status and response data, adding the new worker_id. Existing access checks SHALL apply.

#### Scenario: Retry or conflict

- **WHEN** an authorized caller retries the same operation key and inputs
- **THEN** the original receipt is returned without duplicate effects
- **AND** changed input under a Take or Finish key returns 409 board_work_request_conflict

#### Scenario: Reject invalid finish

- **WHEN** a user omits the summary, uses whitespace only or sends unsupported fields
- **THEN** the server returns 400 validation_error without removing a worker
- **AND** an unavailable worker on the authorized card, a stale target or a scenario-controlled worker returns 409 board_worker_conflict for an otherwise valid finish

### Requirement: Active workers and task history reads

Supporting board and card responses SHALL include active_workers and result_count. Each worker SHALL expose id, origin, started_at, actor or roster and applicable session and launch IDs. Authenticated GET on the v1 card /results subresource SHALL return cursor-paged task history, newest committed first, with immutable IDs, timestamps, outcomes, attribution, source metadata, summaries and optional document references.

#### Scenario: Older result and stable pagination

- **WHEN** a client pages through equal-time entries while another result arrives
- **THEN** continuation yields older entries without duplication and existing legacy documents remain accessible with an absent summary
- **AND** current worker lists and history use the original project's access and board availability rules

#### Scenario: Preserve attachments

- **WHEN** cancellation or failure records a textual outcome
- **THEN** the task history includes it while the v1 project document list, run document reference and attachment API expose no new document for that outcome
