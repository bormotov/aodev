# Agent Change Plans Specification

## Purpose

Let an agent prepare a declarative setup for the user to review and approve, with durable records of the proposed additions and their outcomes.

## Requirements

### Requirement: Agents opt in to submitting plans

The harness SHALL offer `submit_change_plan` only in eligible interactive regular server turns for an active, durable agent with effective proposal permission inherited or set on the agent, a tool-capable backend, a bound human reviewer, and durable plan storage. The opt-in SHALL default to false for new and existing agents. Tool execution SHALL enforce the same eligibility.

#### Scenario: An agent has never opted in

- **WHEN** an older or newly created agent has no effective proposal permission
- **THEN** its turn cannot submit a plan

#### Scenario: The turn cannot support human review

- **WHEN** a turn is non-interactive, conformance-only, CLI-only, or lacks a tool-capable backend, reviewer, or durable plan storage
- **THEN** it cannot submit a plan

### Requirement: Plans declare additions and references

A plan SHALL contain a bounded, nonempty list of keyed creations and configuration edits for supported targets. References SHALL identify eligible existing resources or items in the same plan. The system SHALL accept only the documented fields and SHALL reject security settings, credential fields, and recognized secrets in text. For agent model selection the referenced backend SHALL already be configured, and an explicit model SHALL identify an eligible exact model.

#### Scenario: A plan describes a related setup

- **WHEN** the plan creates a workspace, projects under it, a managed Skill, and a workspace-bound agent attached to that Skill
- **THEN** each item and reference has a stable identity within the plan

#### Scenario: The agent submits invalid fields or references

- **WHEN** an item supplies unknown fields, a security setting, a credential, an unknown backend or model, a duplicate item key or creation target, or an invalid reference
- **THEN** the tool returns safe item and field diagnostics and stores no pending plan
- **AND** an agent can submit a corrected plan

### Requirement: Plan scope and authority come from the proposer

The system SHALL derive plan authority from the stored agent, its eligible session context, and host policy. Creation or editing in an existing workspace SHALL be limited to the eligible workspace for that session. Creating a workspace, global agent, or global Skill SHALL require a global proposer and an explicit host-managed grant. The system SHALL enforce these limits on submission and application, without disclosing foreign resources.

#### Scenario: A workspace-bound agent proposes global additions

- **WHEN** the plan asks to create a global Skill, a global agent, or a new workspace
- **THEN** validation rejects those items

#### Scenario: A global agent provisions a new workspace

- **WHEN** the global proposer has the host-managed grant and a plan includes a new workspace
- **THEN** the plan can include its projects and workspace-bound agents

#### Scenario: Authority changes before approval

- **WHEN** the proposer loses proposal permission, the grant, or the eligible scope required for a pending addition
- **THEN** application reports the affected item as failed and leaves the target untouched

### Requirement: Plan-created agents cannot acquire new privileges

The system SHALL limit a plan-created agent's effective tools, capabilities, and resource access to the authority permitted by the plan and held by the proposer. This limit SHALL persist across restarts and apply each time the created agent runs. Skill references SHALL be visible in permitted proposer and target contexts. A plan SHALL grant neither plan submission nor host-managed creation authority.

#### Scenario: Host defaults would give the new agent additional tools

- **WHEN** a plan-created agent starts a turn after restart with a backend or host configuration that normally exposes additional tools
- **THEN** only plan-permitted capabilities within its authority ceiling are available
- **AND** prompts and attached Skills cannot expand that ceiling

### Requirement: Valid plans remain pending for explicit human approval

The system SHALL store validated plans with an immutable payload, plan identity, proposer identity, session and turn, and a bound human reviewer. Only that reviewer SHALL be able to approve the exact stored plan through a trusted human action. Approval SHALL be distinct from conversation and agent tool results. Submitting a plan SHALL leave the proposed resources and directories untouched.

#### Scenario: A pending plan survives restart

- **WHEN** the system restarts after a successful submission
- **THEN** the pending plan and its summary can be retrieved in the originating session

#### Scenario: A caller attempts to substitute or approve a plan

- **WHEN** an agent, a different human, a conversational reply, or an approval carrying replacement items attempts to apply a plan
- **THEN** the system leaves the plan pending and applies no items

### Requirement: Review summaries describe the actual additions

The system SHALL derive a readable summary from the stored plan. It SHALL show proposed operations, item names, scopes, relative directories, model choices, Skill links, and reviewable prompt and Skill content. Agent-supplied text SHALL be displayed as inert data. Validation, summaries, and audit output SHALL exclude credentials and raw provider diagnostics.

#### Scenario: An instruction field contains markup

- **WHEN** a reviewer reads a plan whose system prompt or Skill body contains markup or a claim of approval
- **THEN** the summary presents it as plan content and confers no authority

### Requirement: Workspace and project directory creation stays contained

The system SHALL exclusively create each new workspace directory beneath a trusted host-configured parent and durably register its identity and directory. Project directories SHALL be created exclusively and strictly inside the owning workspace using relative paths. The system SHALL validate containment again during creation and reject traversal, unsafe links, changed roots, and existing destination entries.

#### Scenario: The host parent is unavailable

- **WHEN** a plan requests a new workspace and no usable parent is configured
- **THEN** validation rejects the workspace item

#### Scenario: A path changes while a plan is pending

- **WHEN** a path component has become a symbolic link or the trusted root no longer matches at application
- **THEN** the system reports failure and writes nothing outside the eligible root

### Requirement: Approval produces additive per-item outcomes

The system SHALL apply only approved creations and edits after human approval. For creation an existing item or destination SHALL produce a conflict and remain untouched. A reference to a new plan item SHALL resolve only when that item succeeds. The system SHALL report outcomes for every item, skip failed dependencies, and continue independent additions after partial failure.

#### Scenario: A collision occurs before application

- **WHEN** another operation creates a target for a pending item
- **THEN** application reports a conflict for that item and skips its dependents
- **AND** it applies eligible independent items

#### Scenario: A new item links to an existing resource explicitly

- **WHEN** an item references an eligible existing workspace or Skill by its validated reference
- **THEN** creating the new item leaves that resource untouched

### Requirement: Application is repeatable and auditable

The system SHALL durably record the approver before applying items and retain the result of each item, including any persistent filesystem effect. Repeated or concurrent approval of the same plan SHALL reuse the original approval and existing progress or outcomes. Recovery SHALL distinguish effects of that approval from unrelated conflicts. Audit history SHALL identify who proposed and approved the plan, what changed, and all terminal item outcomes.

#### Scenario: Application stops partway through

- **WHEN** a process interruption occurs between operations or during a directory operation
- **THEN** recovery uses the existing approval and reconciles effects before resuming
- **AND** it preserves successful additions, avoids duplicates, and reports any partial failure

#### Scenario: A completed plan is approved again

- **WHEN** the same approver repeats approval after the plan reaches a terminal state
- **THEN** the system returns the stored outcomes without applying items again

#### Scenario: HTTP apply is repeated after completion
- **WHEN** the approver repeats the HTTP apply operation after completion
- **THEN** the API returns the documented lifecycle conflict and the stored outcomes remain available through plan detail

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

### Requirement: Review detail exposes structured proposal items

Implementations supporting enhanced review SHALL advertise `change-plan-review` alongside `change-plans`. Plan detail and successful decision responses SHALL include an additive structured projection of the immutable proposal in proposal order, keyed by the same item keys as application outcomes. The existing plain-text summary SHALL remain available.

#### Scenario: A reviewer inspects a linked setup
- **WHEN** a reviewer fetches detail for a plan containing workspaces, projects, agents and Skills
- **THEN** each proposed item has a key, kind, name and its reviewable fields, including applicable scope and relative directories
- **AND** agent items include backend, explicit model or backend-default selection, system prompt, and Skill references
- **AND** Skill items include description and body
- **AND** references distinguish items in this plan, existing resource IDs and qualified Skill references
- **AND** the projection excludes credentials, raw provider diagnostics and absolute host target paths

### Requirement: Pending details preview current target conflicts

For enhanced review, a pending detail read SHALL report an advisory conflict assessment for each item using the server's current creation and edit preconditions. The read SHALL have no creation, approval, or journaling side effects. Application SHALL recheck current state independently of the preview.

#### Scenario: A target already exists before review
- **WHEN** a supported name or destination check finds an existing target whose conflict can be disclosed to the reviewer
- **THEN** detail marks the item as a conflict with a safe reason and marks its direct and transitive dependents as expected to skip
- **AND** an explicit reference to an eligible existing resource does not itself count as a conflict

#### Scenario: The reviewer cannot inspect a target
- **WHEN** a check would require inspecting or disclosing foreign resources, or current state cannot be checked safely
- **THEN** the assessment indicates that the check is unavailable for that item without exposing the foreign resource or its state
- **AND** the result for a restricted check does not vary with the existence of a foreign resource

#### Scenario: An eligible target has no detected conflict
- **WHEN** the supported checks find no conflict for an item
- **THEN** the assessment reports no conflict detected at review time

#### Scenario: A collision appears after preview
- **WHEN** the reviewer applies a plan after a target becomes occupied
- **THEN** application records the actual conflict and applicable dependency skips under the existing decision contract

### Requirement: Enhanced session history includes every plan status

With `change-plan-review`, `GET /v1/sessions/{session_id}/change-plans` SHALL accept `status=all` to return the viewer's plans in every lifecycle state. The request SHALL use the existing reviewer, session, filter binding and ordering rules for cursors. Existing list defaults, filters and overall applied audit behavior SHALL remain unchanged.

#### Scenario: A reviewer returns to a session with previous decisions
- **WHEN** the reviewer pages through the session's `status=all` list
- **THEN** their pending, applying, declined and applied plans are discoverable
- **AND** a cursor for `status=all` cannot be used with another status, session or reviewer

### Requirement: Proposed directory paths follow destination filesystem rules

`submit_change_plan` SHALL apply the filesystem naming and applicable path limits to supplied workspace and project `directory` values. A violation SHALL identify the affected item, field and naming reason through the existing field diagnostics and prevent submission. Application SHALL recheck names using the resolved destination and report naming failures through the existing item outcome.

#### Scenario: An invalid directory name is proposed

- **WHEN** an otherwise valid plan contains an invalid or overlong directory component in a workspace or project item
- **THEN** the tool returns a filename, directory-name or path-length diagnostic for that item's `directory` field
- **AND** the plan does not enter pending review

#### Scenario: Destination limits differ at application time

- **WHEN** an approved plan's directory name no longer meets the destination filesystem rules at application time
- **THEN** the affected item reports the directory naming failure through its outcome
- **AND** the invalid directory is not created

### Requirement: Typed configuration proposals
`submit_change_plan` SHALL support creating roles and assigning them, pinning and resetting settings and proposing permitted creations and edits for agents, managed Skills, projects, workspaces, backends, integrations, session settings and managed server configuration wherever supported by the resource contract. Proposals SHALL exclude deletion, credentials, host policy, security controls and arbitrary commands.

#### Scenario: Assign a new role
- **WHEN** an authorized agent proposes a role and an existing agent's assignment to it with a pin reset
- **THEN** the assignment depends on successful creation and submission changes neither target

### Requirement: Review exact edits
Supporting servers SHALL advertise `change-plan-edits`. Reviewer-only HTTP detail and WebUI pending and applied views SHALL show immutable safe before and after values, explicit versus inherited choices, affected resources and restart effects. Only the bound human SHALL approve the exact stored plan through a trusted decision that acknowledges edit support. Legacy approval without that acknowledgment SHALL leave edit plans pending.

#### Scenario: Review a shared role
- **WHEN** a reviewer opens a role edit
- **THEN** the preview distinguishes affected agents from pinned exceptions and shows effective changes
- **AND** declining leaves all settings untouched

### Requirement: Preserve authority across edits
Submission and application SHALL enforce current scope, explicit host authorization for global operations, resource policy and durable ceilings. The server SHALL reject direct and indirect self-escalation including role changes, resets, delegation and combined effects. It SHALL withhold inaccessible references and current values from unauthorized proposers.

#### Scenario: Reset expands proposer authority
- **WHEN** a reset combined with a shared role edit would grant the proposer additional tools
- **THEN** submission rejects the plan even if each operation appears safe in isolation

### Requirement: Conditional durable updates
Application SHALL recheck reviewed state including inherited inputs and affected membership atomically with each edit. Stale edits SHALL conflict without overwriting changes. Lost authority SHALL fail closed. Edit outcomes SHALL distinguish successful updates, conflicts, failures and skipped dependencies, survive restart and preserve the original review and audit history.

#### Scenario: Concurrent edit during review
- **WHEN** a role gains an assignment after preview and the reviewer approves the stored plan
- **THEN** the role edit conflicts, dependent items skip and independent authorized items can proceed

#### Scenario: Interrupted update
- **WHEN** application resumes after a saved edit
- **THEN** the edit is recorded once and unrelated later changes are preserved
