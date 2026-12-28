## ADDED Requirements

### Requirement: Board edit approval preview

Servers advertising `project-board-edit-approval` SHALL also advertise tool-approvals and project-kanban-board. Edit requests in listPendingToolApprovalRequests and tool_approval.requested SHALL have eligible_for_reuse false and an identical persisted preview with kind board_card_edit, opaque preview_id, project and card IDs and names, revision, reason and ordered changed fields with before, after and unified diff text. Existing request bindings SHALL remain present.

#### Scenario: Reconnect to a proposal

- **WHEN** a client reconnects after a request event
- **THEN** the pending list supplies the same comparison, including explicit nulls and field boundaries
- **AND** unrelated approvals retain their existing contract without requiring preview fields

### Requirement: Answer an exact board preview

The existing authenticated answerToolApprovalRequest operation SHALL accept optional preview_id. For board edits it SHALL require the matching ID with allow_once and accept deny without it. Only the intended user SHALL be able to decide. Inputs SHALL remain strict and SHALL NOT accept replacement values. A successful allow_once SHALL mean the edit committed. Identical answer retries SHALL return the original resolution.

#### Scenario: Generic or unauthorized approval

- **WHEN** a client submits allow_once without a matching preview_id or submits extra mutation fields
- **THEN** the server returns 400 validation_error without consuming a pending request
- **AND** allow_in_session returns 409 tool_approval_ineligible and creates no permission

#### Scenario: Conflicts and interruptions

- **WHEN** an answer targets a stale, cancelled, failed or expired request or contradicts a recorded decision
- **THEN** it returns 409 tool_approval_not_pending without writing the card
- **AND** stale reviews use the existing failed lifecycle with edit outcome stale in the resolution event and history

### Requirement: Retrieve board review history

Supporting servers SHALL provide authenticated `GET /v1/sessions/{session_id}/board-edit-reviews` with operation ID listBoardEditReviews. It SHALL return cursor-paged terminal reviews newest first with request and call bindings, preview and outcome applied, denied, stale, cancelled, failed or expired. The tool_approval.resolved event SHALL include the edit outcome for board proposals. Existing approval outcomes SHALL keep their meanings.

#### Scenario: Recover a transcript

- **WHEN** the user loads history after a resolved proposal
- **THEN** the review is present exactly once for that request and absent from pending requests
- **AND** a review is never returned through a different session or to a caller lacking session access

#### Scenario: No extension

- **WHEN** the server omits project-board-edit-approval
- **THEN** the client uses existing approval behavior and makes no review history requests
