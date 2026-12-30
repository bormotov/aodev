# task-relations Specification

## Purpose

Preserve how one board task led to another and let users and agents see which prerequisites must finish before work can start.

## Requirements

### Requirement: Typed relations on one board

Each relation SHALL have a stable opaque ID, two distinct cards on the same available board, a kind, nonblank reason, creation time and originating session and message references when available. A derived card points to its source via derived_from, a dependent to its prerequisite via depends_on, and related_to is symmetric. Both directions SHALL be discoverable. Only depends_on restricts starts.

#### Scenario: Independent meanings

- **WHEN** B derives from A and also depends on A
- **THEN** both links appear on B and their inverses Produced and Blocks appear on A
- **AND** removing the dependency leaves provenance intact

#### Scenario: Related pair

- **WHEN** an agent links A to B as related and another links B to A as related
- **THEN** each card has one such reference and the original reason remains intact

#### Scenario: Scope and retention

- **WHEN** an endpoint belongs to another board or is inaccessible
- **THEN** the operation fails without revealing inaccessible details or writing a partial link
- **AND** existing relations survive board suspension, re-enabling and movement or deletion of an originating chat

### Requirement: Result provenance

A derived_from link SHALL optionally identify one existing result or a current worker of its source card. The system SHALL validate ownership and resolve an active reference to that worker's exact terminal result atomically, including failure and cancellation. A card-level link SHALL remain card-level. Result-specific navigation SHALL preserve immutable result content.

#### Scenario: Parallel work

- **WHEN** an agent creates B from A's active worker W and another worker of A finishes first
- **THEN** B remains tied to W until W ends and appears under W's result only
- **AND** removing the link before W ends prevents it from reappearing

#### Scenario: Later follow-up

- **WHEN** two different results on A each lead to B
- **THEN** both origins can be followed independently
- **AND** a foreign result, stale worker or simultaneous result and worker selector is rejected on fresh creation

### Requirement: Acyclic dependencies

The server SHALL reject every depends_on edge that would close a directed cycle, including self-dependency. Validation and insertion SHALL be atomic across concurrent calls. The error SHALL identify the complete closed path in dependency order by ID and title, including the proposed edge. Other kinds SHALL be ignored for cycle detection.

#### Scenario: Cycle diagnostic

- **WHEN** A depends on B, B depends on C and C would depend on A
- **THEN** the error identifies C → A → B → C and the graph remains unchanged

#### Scenario: Concurrent edges

- **WHEN** opposite edges pass independent previews and are accepted concurrently
- **THEN** at most one commits and the other fails with the cycle or stale review diagnostic, including the cycle path if the edge now closes a cycle

### Requirement: Admission depends on direct prerequisites

Every fresh human or agent Take, Take into chat and Run in any column SHALL require all direct prerequisites in Done by stable column identity at admission. The check SHALL commit atomically with admission. A blocked request SHALL report every unfinished direct blocker and leave no worker, launch, session, turn, message, association or board mutation. Existing access and eligibility checks SHALL still apply.

#### Scenario: Reopen after admission

- **WHEN** A reopens while B depends on A and has an active worker
- **THEN** that worker may continue and finish, while a new start on B is blocked
- **AND** completed dependents retain their column and only direct prerequisites govern further starts

#### Scenario: Stalled prerequisite

- **WHEN** the last worker of a prerequisite fails or is cancelled and the card stays In progress
- **THEN** the prerequisite still blocks until Done or removal of the dependency
- **AND** reading, editing, linking and finishing remain available under their usual rules

#### Scenario: Replay after reopening

- **WHEN** an authorized caller retries an admitted request with identical input after a prerequisite reopens
- **THEN** the original receipt is returned without performing another start and changed input retains the existing conflict behavior

### Requirement: Negotiated relation reads and updates

Servers advertising task-relations SHALL support project-kanban-board, task-result-history and project-board-edit-approval. Authorized board and card reads SHALL include direct relation references and unresolved blockers with current IDs, titles and column identities. Start conflicts SHALL return HTTP 409 with code board_dependency_blocked and structured blocker references. Each effective mutation SHALL produce one durable board.updated in the same transaction.

#### Scenario: Refresh and compatibility

- **WHEN** a blocker finishes or reopens
- **THEN** refreshed reads show the new availability without separate writes or events for dependent cards
- **AND** servers without the capability retain existing behavior and clients omit unsupported controls

#### Scenario: Link mutation

- **WHEN** a creation includes multiple relations or a worker ends with pending provenance
- **THEN** the enclosing mutation emits one board event and retries, rejected operations and no-ops emit none

### Requirement: Project-bound relation tools

Eligible agents SHALL use project_board_add to create a card with its own links atomically, project_board_link to connect existing cards and project_board_unlink to remove one exact link. project_board_inspect SHALL expose direct references, current blockers, scoped card and result lookup and optional column and ready filters. The server SHALL derive scope and actor from the calling session.

#### Scenario: Creation and retry

- **WHEN** the agent creates B with links including B's own prerequisites
- **THEN** all links and B commit together without a relation approval or none commit
- **AND** a retry with matching creation input returns the same card without recreating removed links, while changed links conflict

#### Scenario: Discover eligible backlog

- **WHEN** an agent requests backlog with ready true
- **THEN** it receives only cards without unresolved dependencies in that column and can fetch referenced context explicitly
- **AND** inspection alone neither takes work nor creates session associations

#### Scenario: Guide independent work

- **WHEN** an agent decomposes work with the bundled board Skills
- **THEN** guidance calls for recording provenance and actual prerequisites with short reasons in the user's language, explaining parallel branches and their joins to the user and retaining the explanation in the decomposition summary when recording a result
- **AND** the agent is instructed to fetch only relevant referenced material through tools

### Requirement: Exact approval of sensitive relation changes

Adding a dependency to an existing card and removing any link SHALL require a fresh authenticated one-use decision on the exact server-prepared preview. Adding related_to or derived_from alone SHALL need no such review. A preview SHALL bind the call, actor, project, endpoints, revisions, kind, direction, reason and applicable provenance or link ID. The server SHALL revalidate access and graph constraints at commit.

#### Scenario: Informed choice

- **WHEN** an agent proposes a protected mutation
- **THEN** the inline review shows the agent, project, both cards, direction, effect and reason with approval left and cancellation right
- **AND** reconnect restores the same pending comparison and an identical decision retry cannot repeat a write

#### Scenario: No bypass

- **WHEN** review is unavailable, rejected, interrupted, superseded or answered only via chat, ask_user or a reusable grant
- **THEN** no protected mutation occurs and stale proposals require a new call
- **AND** creating a new card cannot introduce a prerequisite for a pre-existing card without review

### Requirement: Relation navigation on both boards

Project and Session views SHALL stably place unblocked cards first within each column. Blocked cards SHALL show a lock and clickable titles of all unfinished direct prerequisites without expansion. All applicable start buttons SHALL be disabled. An expandable Links section SHALL group Derived from, Produced, Related to, Depends on and Blocks with navigation, state and reasons. Each expanded result SHALL link its own produced tasks.

#### Scenario: Unlock while browsing

- **WHEN** the last blocker reaches Done
- **THEN** both views remove the lock and restore normal start eligibility and ordering without changing the dependent's column
- **AND** other unavailable actions remain disabled for their original reasons

#### Scenario: Navigate history

- **WHEN** a user follows a blocker or produced task from either view
- **THEN** the destination card opens in the corresponding board context and Back restores the prior location
- **AND** navigation does not start work or edit relations
