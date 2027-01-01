# task-artifact-references Specification

## Purpose

Let users and agents follow the OpenSpec material a task uses and the artifacts a particular result produced, in both directions and after archival.

## Requirements

### Requirement: Project-scoped input and output references

An input SHALL belong to a card and an output to one immutable result on that card. Each link SHALL have an opaque ID, kind openspec, canonical OpenSpecReference, creation timestamp, optional reason, known change creation date and available origin session and message IDs. Only the owning project's eligible targets SHALL be attachable. The same artifact MAY have multiple independent owners.

#### Scenario: Reuse one artifact

- **WHEN** an agent publishes a Tasks section with a result and two later cards use it as input
- **THEN** the result and each card have separate references to that section
- **AND** detaching one input leaves the result and the other input intact

#### Scenario: Exact destinations

- **WHEN** the target is a change, Proposal, Design, Specs tab, named delta, Tasks or a particular Tasks section in Current or Archived
- **THEN** the link preserves every applicable selector and the exact namespace
- **AND** a missing, ambiguous, malformed or out-of-project target fails fresh attachment without substitution

#### Scenario: Origin changes

- **WHEN** the originating session moves or is deleted
- **THEN** the link stays with its card or result and inaccessible origin references are omitted from reads

### Requirement: Agent-managed attachments

Eligible board agents SHALL be able to supply optional artifacts on project_board_add and project_board_finish and attach a single input with project_board_attach without separate artifact approval. The server SHALL derive actor, project and origin from the tool context. Validation SHALL precede any effective write. No tool SHALL add or remove outputs on an existing result.

#### Scenario: Atomic creation

- **WHEN** an agent creates a card with relations and several inputs and one input is invalid
- **THEN** no card, relation, association, attachment or board event is created

#### Scenario: Parallel completion

- **WHEN** two workers finish in reverse order with different outputs
- **THEN** each output belongs only to its worker's result
- **AND** an invalid output on a fresh Finish leaves the worker active and appends no partial result

#### Scenario: Retry and duplicate

- **WHEN** an authorized caller repeats the original successful creation or Finish after archival or input removal
- **THEN** existing receipt semantics apply without revalidating the old path or recreating links
- **AND** changed artifact input under the same receipt key conflicts

#### Scenario: Attach twice

- **WHEN** an agent attaches an already linked destination to the same input owner
- **THEN** one link remains with its original ID, reason and provenance and no extra mutation event

### Requirement: Exact one-use review for detaching inputs

Each project_board_detach SHALL require a nonblank removal reason and a fresh authenticated decision for that call and exact input. The inline preview SHALL identify the requesting participant, project, card, target and rationale. Approval SHALL precede cancellation visually. Review SHALL bind the link ID and displayed destination. Generic approvals, chat text, ask_user and reusable grants SHALL never authorize removal.

#### Scenario: Reload and confirm

- **WHEN** the intended user reloads a pending review and explicitly approves once
- **THEN** only the reviewed input disappears and an identical decision retry returns the recorded outcome
- **AND** no OpenSpec file, result or other owner's link is removed

#### Scenario: Stale or unavailable review

- **WHEN** the link was replaced, the displayed destination changed, access was lost, the user declined or review was interrupted or unavailable
- **THEN** the proposed removal cannot commit and a later attempt requires its own review

### Requirement: Reconcile stored references after archival

The system SHALL reconcile stored links after observed OpenSpec changes and on access when external moves or name reuse are possible. A proven move SHALL update all matching input and output destinations together, retaining selectors, IDs, origin and reasons. It SHALL preserve summaries, result membership, original admission snapshots and exact archived bindings. Reconciliation SHALL require no user approval.

#### Scenario: Archive outside the application

- **WHEN** a change moves to a uniquely matching archive location without emitting an event
- **THEN** subsequent board and reverse reads agree on the full archived name, including after restart
- **AND** the read-only OpenSpec resolver retains its existing behavior

#### Scenario: Reused name

- **WHEN** a newer active change reuses the former name before refresh
- **THEN** evidence from link creation and the declared creation date distinguishes the original archive where possible
- **AND** a later activation of the same name cannot redirect an already archived link

#### Scenario: Several moves before refresh

- **WHEN** two occurrences share a name and are archived between observations
- **THEN** links with distinguishing evidence resolve to their own occurrence
- **AND** uncertain references stay ambiguous without assigning the newest, first or merely unused archive or advertising a false backlink

#### Scenario: Target unavailable

- **WHEN** a document disappears, a section cannot be resolved, or OpenSpec is temporarily unavailable
- **THEN** the board remains usable, the link is retained with an appropriate unavailable state and no misleading destination opens
- **AND** a missing document alone never causes the system to switch to another change

### Requirement: Negotiated board and reverse reads

Servers advertising task-artifact-references SHALL support task-result-history, project-kanban-board, project-board-edit-approval and openspec-artifact-references. Authorized board and card reads SHALL expose inputs and task result reads SHALL expose each result's outputs. A project-scoped reverse read SHALL return each linked card once per exact change, including current state, all applicable Input and Result roles and matching result IDs.

#### Scenario: Several roles and artifacts

- **WHEN** one card uses Design and Tasks and two of its results publish deltas of that change
- **THEN** the change lists one card with both roles and both result IDs
- **AND** removing the final input removes only its Input role

#### Scenario: Independent capabilities and access

- **WHEN** the board is disabled or inaccessible
- **THEN** OpenSpec remains usable without disclosing card data
- **AND** when OpenSpec is disabled, ordinary board operations remain available and previously stored references survive re-enabling

#### Scenario: Refresh and compatibility

- **WHEN** one effective attachment, detachment, combined creation, Finish or reconciliation batch commits
- **THEN** one durable board.updated is recorded transactionally for that mutation and retries and no-ops emit none
- **AND** older clients and servers retain existing board and OpenSpec flows

### Requirement: Artifact navigation in both contexts

Both board views SHALL provide expandable Artifacts grouped by change and links inside the corresponding expanded results. They SHALL identify document types, section labels, archived targets and unavailable or ambiguous references. Both OpenSpec views SHALL offer a collapsible list of linked tasks with Input and Result labels. Navigation SHALL preserve the project or session host and support Back.

#### Scenario: Follow a section from a conversation

- **WHEN** a user opens a linked Tasks section in the compact board
- **THEN** the same session's OpenSpec panel opens at that heading and a backlink opens the corresponding panel card without submitting a turn

#### Scenario: Follow an archived output from the project

- **WHEN** a user follows an archived delta from a result in Project view
- **THEN** the exact delta opens in the project workspace and its linked tasks lead to project board cards without creating a session

#### Scenario: No manual attachment controls

- **WHEN** a user creates or finishes a task manually
- **THEN** the existing forms and operations remain unchanged and neither view offers a manual attachment editor

### Requirement: Agent inspection and guidance

project_board_inspect SHALL expose available input and result references with resolution state under existing project access rules. Bundled board Skills SHALL explain input versus output ownership, supported selectors, optional reasons, precise worker attribution, reviewed input removal and handling of unavailable targets. Artifact content SHALL NOT be fetched into agent context automatically.

#### Scenario: Inspect work products

- **WHEN** an agent inspects a result and its owning card
- **THEN** it can distinguish the result's outputs from card inputs and reuse an authorized reference on a later task without receiving Markdown bodies
