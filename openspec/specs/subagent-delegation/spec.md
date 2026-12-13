# subagent-delegation Specification

## Purpose

Let an agent delegate individual assignments to configured executors and process their asynchronous results while users observe and can stop the work.

## Requirements

### Requirement: Agent definitions configure delegation
Each agent definition SHALL support an allowlist of executor agent IDs with short task-selection descriptions, a simultaneous assignment limit (default 3), and a maximum delegation depth (default 2). Existing agents SHALL default to an empty allowlist. The agent editor SHALL expose these settings. Self-delegation SHALL require the same explicit registration as any other executor.

#### Scenario: Choose a specialist
- **WHEN** a configured architect starts a turn
- **THEN** its delegation tool presents eligible executors with their guidance, and the server rejects unlisted or inaccessible executors

### Requirement: Launch one isolated worker per assignment
A successful launch tool call SHALL durably start one new session for one task and return its ID without waiting for completion. The worker SHALL begin with the explicit assignment attributed to the caller. It SHALL retain the immediate parent link and use its own agent configuration and authorized project context. Parent conversation history SHALL be excluded from worker history and prompt.

#### Scenario: Parallel assignments to the same executor
- **WHEN** the parent assigns two different tasks to one allowed agent definition
- **THEN** it receives two child IDs and each executor has independent history, limits and execution

### Requirement: Bound concurrency and delegation depth
The service SHALL count active direct assignments per launching instance. User sessions and interactive branches SHALL start at delegation depth zero. Each delegation SHALL increase depth by one and respect the chain's maximum and any tighter executor limit. Rejected launches SHALL return a tool error with the reason and create no work.

#### Scenario: Last slot is contested
- **WHEN** two launches compete for the third active slot at the default limit
- **THEN** one succeeds and the other receives the current count, limit and guidance to wait for completion

#### Scenario: Default depth exhausted
- **WHEN** an executor at depth two tries to launch another executor under the default ceiling
- **THEN** the call reports the depth limit even if a slot is free

### Requirement: Terminal assignments publish one outcome
An executor SHALL be able to signal assignment completion explicitly with its result. Success, failure with reason, and cancellation SHALL each release capacity and enqueue exactly one identified terminal outcome for the immediate parent. A turn ending while waiting for descendants SHALL leave the assignment active.

#### Scenario: Cancellation competes with success
- **WHEN** two attempts terminalize the same assignment
- **THEN** exactly one outcome is committed, one slot is released and the parent receives one result

### Requirement: Deliver results individually
Each parent SHALL have a durable queue. Each terminal outcome SHALL be recorded in its launching session and initiate a separate serialized parent turn when the parent can execute. A terminal parent assignment SHALL retain later outcomes in its session history without reopening the assignment. Parent termination SHALL allow its existing descendants to continue.

#### Scenario: Three completions while parent is busy
- **WHEN** three results arrive during an active parent turn, including one while awaiting human input
- **THEN** each waits its turn and is delivered in durable enqueue order through three distinct turns after the parent is available

#### Scenario: Restart with outstanding delivery
- **WHEN** the service restarts between completion and parent processing
- **THEN** the outcome remains available and cannot create duplicate parent turns or duplicate transcript entries

#### Scenario: Late grandchild
- **WHEN** a grandchild finishes after its launching assignment was cancelled
- **THEN** its result is written to that launcher's session and the cancelled assignment stays terminal

### Requirement: Users observe and stop delegated work
Authorized users SHALL be able to read an executor session and stop its assignment, including between turns. Human chat, question answers and interactive branch submission SHALL be unavailable there. A stop SHALL produce the cancelled outcome and leave descendants running.

#### Scenario: Stop a waiting executor
- **WHEN** the user opens an executor waiting for its child and selects Stop
- **THEN** the assignment becomes cancelled, its own parent receives the outcome and the child continues independently

### Requirement: Active work protects the entire subtree
Deleting a session SHALL be refused if it or any descendant is an active assignment, including with recursive confirmation. The interface SHALL identify accessible blockers and link to their sessions so the user can stop them manually. Once eligible, normal leaf or confirmed subtree deletion SHALL apply.

#### Scenario: Active grandchild blocks deletion
- **WHEN** the user requests removal of a tree containing an active grandchild
- **THEN** no session is removed or automatically stopped, and the user can open that grandchild before retrying deletion
