# Spec Delta

## ADDED Requirements

### Requirement: Continuing assignments in agent context

On task-result-history boards, the acting participant SHALL see active assignments for the current project and session on the admitting turn and later turns while eligible. Each entry SHALL identify the card and worker IDs, title, task type, column role and label, work origin, initiator, executor or roster, assignment to the reader and whether the reader can finish it. The original brief and prior history SHALL retain their admission semantics.

#### Scenario: Finish after a follow-up

- **WHEN** a human starts an ordinary Run with one agent and later asks that agent in the same chat to record the result
- **THEN** the next model request identifies the original card and worker as already assigned, shows the human as initiator and the agent as executor, and permits ordinary Finish
- **AND** project_board_finish with those IDs and a valid summary records the actual finisher and completes the sole worker without requiring Take

#### Scenario: Continue after compaction or restart

- **WHEN** an active worker's original exchange is compacted or the process restarts
- **THEN** the next eligible turn still sees that assignment without needing to infer it from transcript text
- **AND** a completed worker disappears from live assignments, including after a concurrent Finish

#### Scenario: Different speakers and projects

- **WHEN** two memberships use the same agent configuration and only one is assigned
- **THEN** the other membership does not inherit the assignment from the agent ID
- **AND** a moved session, disabled board or revoked access cannot expose old project assignments as current work

#### Scenario: Distinct work in one conversation

- **WHEN** several active tasks belong to this participant in the same session
- **THEN** each is separately identifiable and the original turn's task is distinguishable from ongoing work
- **AND** viewing these entries or failing an unrelated later turn does not settle, rebind or cancel earlier workers

### Requirement: Reuse an existing assignment on agent Take

After access and receipt checks, project_board_take SHALL atomically reuse the sole matching ordinary active worker for the same card, session and assigned membership. A match includes Run, Take into chat or agent Take. Reuse SHALL return the original worker ID, origin and snapshot, indicate reuse and leave the card, taker, revision, session links, history, start time and events unchanged. With no match the normal admission rules apply.

#### Scenario: Agent takes its own Run

- **WHEN** a roster member calls project_board_take after a human launches their card
- **THEN** that agent receives the existing Run worker with no extra active worker, take origin or board.updated event
- **AND** the worker remains attributed to the original launch even when a prerequisite has since reopened

#### Scenario: Repeated and concurrent calls

- **WHEN** two fresh agent Take calls race for one unassigned card from one session membership
- **THEN** both return the same worker and at most one start and one take origin commit
- **AND** an authorized retry of either successful call after Finish returns its receipt without reopening work

#### Scenario: Deliberate parallel work

- **WHEN** an unassigned participant or a different session takes the same card
- **THEN** a separate worker can start subject to the normal rules
- **AND** explicit human Take, Run and Take into chat retain their existing fresh-start and retry behavior

#### Scenario: Shared and ambiguous work

- **WHEN** any member of a shared ordinary roster takes the same task in that session
- **THEN** the shared worker matches once regardless of roster size
- **AND** several matching workers produce an ambiguity diagnostic with eligible IDs, origins and start times without selecting one or creating more work

#### Scenario: Scenario control

- **WHEN** the matching assignment belongs to an automated scenario
- **THEN** agent Take cannot duplicate that assignment or turn it into ordinary work and manual Finish remains unavailable

### Requirement: Explain agent work responsibility

The runtime SHALL give concise guidance with assignment context even if a board Skill is never loaded. Tool descriptions and bundled board Skills SHALL explain how to inspect current assignments, avoid a second Take, distinguish the initiator from executors and finish only the intended eligible worker. Ambiguous work SHALL be clarified before Finish. Context flags SHALL reflect existing authorization and confer no permissions.

#### Scenario: Agent uses inspect

- **WHEN** project_board_inspect returns active workers in the agent's current project
- **THEN** the agent can distinguish its own assignment from other workers, identify whether Finish is available and see why a scenario controls its own outcome
- **AND** a human initiator alone does not make an ordinary Run ineligible

#### Scenario: No implicit completion

- **WHEN** the agent sends an ordinary response without an explicit Finish
- **THEN** the assignment stays active and no extra tool call, chat message or result is synthesized

## MODIFIED Requirements

### Requirement: Agent board links and guidance

Card creation via project_board_add and fresh work via project_board_take SHALL record creation and take associations respectively. Reusing work SHALL preserve existing origins without adding a take. Existing board tool results containing cards SHALL include minimal linked session references under existing access rules. Bundled overview, creation and taking Skills SHALL explain origins, opaque session and card IDs, and how supported reads can resolve them.

#### Scenario: Follow planning context

- **WHEN** an agent inspects a board with a card created in one conversation and taken in another
- **THEN** the card includes both authorized session IDs and origins without transcripts or automatic context loading
- **AND** a repeated creation request adds no second origin

#### Scenario: Display provenance

- **WHEN** a user opens Linked sessions from either board view
- **THEN** each conversation appears once with its title and origin labels including Created here, Taken by agent, Taken into chat or Run as applicable
- **AND** the user can open available conversations regardless of how they became associated

#### Scenario: Preserve the existing association

- **WHEN** an agent Take reuses a Run or Take into chat worker
- **THEN** the original origin and message reference remain intact without a second take event

### Requirement: Active work belongs to the card

On task-result-history boards, active_workers SHALL identify each current unit of work by opaque worker ID, origin, start time, responsible actor or roster and applicable session, membership and launch references. Active count SHALL equal list length. A group run SHALL register once. Existing taker metadata SHALL remain distinct from the current worker list. No independent attempt lifecycle is required.

#### Scenario: Parallel and repeated work

- **WHEN** a user takes a card, another agent takes it, and a three-agent Run starts
- **THEN** the card has three independently identifiable workers, including one shared group worker
- **AND** retries add no workers, while distinct fresh starts have distinct IDs even for the same actor

#### Scenario: Reopen completed work

- **WHEN** a new start on Done succeeds
- **THEN** the card returns to In progress with a new worker and retains all prior results, links and launches
- **AND** a rejected start leaves the previous state untouched

#### Scenario: Reuse versus fresh work

- **WHEN** an agent receives an existing matching worker through Take
- **THEN** active count and worker identity stay unchanged
- **AND** a new call after that worker has ended can start fresh work subject to ordinary prerequisites
