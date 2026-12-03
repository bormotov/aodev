# Agent Change Plans Spec Delta

## ADDED Requirements

### Requirement: Reviewers discover and list change plans over HTTP

Supporting implementations SHALL advertise `change-plans` in `GET /v1/info`. `GET /v1/change-plans` SHALL list plans across sessions, and `GET /v1/sessions/{session_id}/change-plans` SHALL restrict the same list to one accessible session. Both SHALL use standard cursor pagination, newest submission first with ID as a stable tie-breaker, and accept `status=pending_review` (default) or `status=applied`. Only plans bound to the requesting reviewer SHALL appear.

#### Scenario: A reviewer returns after submitting turns have ended

- **WHEN** the reviewer lists pending plans after the turn streams have closed or the server restarted
- **THEN** the overall list returns their pending plans across sessions and the session list returns the subset for that session
- **AND** plans that are applying, applied, or declined are excluded from the default lists

#### Scenario: A cursor is used with a different list

- **WHEN** a caller supplies an invalid cursor or one issued for another reviewer, session filter, or status filter
- **THEN** the operation returns `400 validation_error`

### Requirement: Plan detail exposes the stored proposal and lifecycle

`GET /v1/change-plans/{plan_id}` SHALL return the bound reviewer's plan, including its ID, originating session and turn IDs, proposing agent ID, submission time, inert plain-text summary, submission validation state, and current status. Status SHALL be `pending_review`, `applying`, `applied`, or `declined`. A persisted plan SHALL report submission validation as `validated`.

#### Scenario: A plan has passed submission validation

- **WHEN** the reviewer reads a pending plan
- **THEN** its validation state describes submission-time validation
- **AND** a change to current resource availability is discovered at application

#### Scenario: A submission fails validation

- **WHEN** the submit tool rejects a proposed plan
- **THEN** no plan appears in the HTTP list and no submission notification is emitted

### Requirement: Change plan HTTP access is bound to the reviewer

Change plan operations and events SHALL use the server-resolved human viewer under the deployment's HTTP authentication policy. Only the stored reviewer SHALL read the plan or decide it. A request SHALL NOT supply an actor identity or replacement plan. Apply and decline SHALL be user API operations and SHALL NOT be offered as agent tools.

#### Scenario: A request fails authentication or plan authorization

- **WHEN** a request lacks valid credentials in a deployment that requires them
- **THEN** the response is `401 unauthorized`
- **WHEN** a viewer requests an unknown plan or one bound to a different reviewer
- **THEN** read, apply, and decline return the same `404 change_plan_not_found` problem with no foreign plan details

#### Scenario: A decision carries a request payload

- **WHEN** a reviewer submits a body to apply or decline, including an actor or replacement items
- **THEN** the operation returns `400 validation_error` without recording a decision

### Requirement: Apply reports item results and supports interrupted work

`POST /v1/change-plans/{plan_id}/apply` SHALL claim approval of the stored plan and recheck current authority, references, and creation targets. A completed first or resumed application SHALL return `200` with the plan and one result per item in proposal order. Item states SHALL be `created`, `conflict`, `skipped_dependency`, or `failed`. A completed attempt SHALL be `applied` even if every item fails or skips.

#### Scenario: Current state has changed

- **WHEN** a target has appeared since submission
- **THEN** the existing target is preserved, the item's state is `conflict`, dependents report `skipped_dependency`, and independent items can still succeed
- **AND** per-item failures are included in the `200` response

#### Scenario: Apply is retried after interruption or while another request is applying

- **WHEN** the same reviewer retries with a recorded approval and unfinished results
- **THEN** the application resumes recorded progress or waits for the request already processing it, with one approval and at most one creation per item

### Requirement: Decline closes a pending plan and decisions exclude each other

`POST /v1/change-plans/{plan_id}/decline` SHALL durably close a pending plan, return `200` with its declined state, and create none of its proposed resources. The approval claim and decline SHALL be mutually exclusive. A new decision on an applied or declined plan, or a decline after approval has been claimed, SHALL return `409 change_plan_not_pending`.

#### Scenario: Apply and decline race

- **WHEN** an apply and decline request contend for the same pending plan
- **THEN** only one decision wins and the losing decision returns `409 change_plan_not_pending`

#### Scenario: A response was lost after completion

- **WHEN** a reviewer repeats apply after application is complete or decline after the plan was declined
- **THEN** the decision returns `409 change_plan_not_pending` and the current record remains readable through GET

### Requirement: Applied plans have durable audit reads

Applied-plan detail SHALL identify the proposer, approver, approval time, and all terminal item outcomes, including created resource IDs and any recorded residual directory effect expressed as a relative path. Audit detail SHALL remain readable by plan ID and discoverable through the overall applied list after restart or deletion of the originating session. The API SHALL omit credentials, absolute host paths, and raw provider diagnostics.

#### Scenario: One item leaves a directory after registration fails

- **WHEN** a completed application has a recorded residual directory effect
- **THEN** the apply response and later detail reads show the failed item and its safe relative directory effect alongside all other outcomes

### Requirement: Session events announce durable change plan transitions

`GET /v1/sessions/{session_id}/events` SHALL stream `change_plan.submitted`, `change_plan.applied`, and `change_plan.declined` to the bound reviewer after their respective transitions commit. Events SHALL identify the plan, session, originating turn, and resulting status. This SSE stream SHALL remain available across turns, with heartbeats at least every 15 seconds.

#### Scenario: A decision is made after the proposing turn ends

- **WHEN** a reviewer subscribes to session events and a plan is submitted, applied, or declined in that session
- **THEN** the stream delivers the transition once in event order, with a stable SSE ID for replay
- **AND** events from other sessions or reviewers are absent, and turn-stream closure does not close the session stream

#### Scenario: A client reconnects or arrives late

- **WHEN** a client reconnects with a retained `Last-Event-ID`
- **THEN** it can replay the events after that ID
- **WHEN** its cursor has expired or it has never subscribed
- **THEN** it can open a fresh stream and use the pending list and plan detail to recover current state without polling
- **AND** expired replay returns `410 events_expired`

## MODIFIED Requirements

### Requirement: Application is repeatable and auditable

The system SHALL durably record the approver before applying items and retain the result of each item, including any persistent filesystem effect. Repeated or concurrent approval of the same plan SHALL reuse the original approval and existing progress or outcomes. Recovery SHALL distinguish effects of that approval from unrelated conflicts. Audit history SHALL identify who proposed and approved the plan, what changed, and all terminal item outcomes.

#### Scenario: Application stops partway through

- **WHEN** a process interruption occurs between operations or during a directory operation
- **THEN** recovery uses the existing approval and reconciles effects before resuming
- **AND** it preserves successful additions, avoids duplicates, and reports any partial failure

#### Scenario: A completed plan is approved again

- **WHEN** the same approver repeats the internal approval operation after the plan reaches a terminal state
- **THEN** the system returns the stored outcomes without applying items again
- **WHEN** the approver repeats the HTTP apply operation after completion
- **THEN** the API returns the documented lifecycle conflict and the stored outcomes remain available through plan detail
