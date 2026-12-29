## MODIFIED Requirements

### Requirement: Card identity and workflow

Each card SHALL have a stable opaque ID, nonblank title, optional description and column, starting in Backlog. On task-result-history servers, Take by a person or agent, Take into chat and Run SHALL add one active worker and enter In progress from any column. Only the last successful finish moves work to Done. Legacy boards retain Backlog to In progress to Done with the original taker and participant finish rules.

#### Scenario: Shared work

- **WHEN** an agent takes a backlog card and another authorized participant finishes that sole worker with a summary
- **THEN** the card retains its ID, shows its original taker and appears in Done

#### Scenario: Unsupported move

- **WHEN** a participant requests completion directly from Backlog or a return from In progress to Backlog
- **THEN** the request fails and the card retains its previous state

#### Scenario: Retry a card creation

- **WHEN** a caller repeats the same creation request with the same creation identifier in a project
- **THEN** it receives the original card ID, while distinct creations may share a title

### Requirement: User-initiated card run

Only an explicit human start SHALL create a run. The server SHALL validate board availability, access, nonblank description, current type and eligible memberships. Each run SHALL create a fresh project session with the confirmed members and submit the unchanged description as the first user message under the type's rules. With task-result-history a run starts one worker in In progress. Legacy runs retain the column.

#### Scenario: Confirm a launch

- **WHEN** a user confirms a valid group launch
- **THEN** the new chat opens with the confirmed group and one shared initial user message containing the description
- **AND** the source chat retains its membership and transcript

#### Scenario: Missing description

- **WHEN** a description is absent, empty or whitespace only
- **THEN** the UI explains why launch is unavailable and the server rejects a direct start without substituting the title

#### Scenario: Unauthorized or invalid attempt

- **WHEN** an agent attempts a run, a board is disabled, the project is wrong or the roster is invalid
- **THEN** no session, message, history entry or board event is created
- **AND** agents have no board tool to start runs

## ADDED Requirements

### Requirement: Active work belongs to the card

On task-result-history boards, active_workers SHALL identify each current unit of work by opaque worker ID, origin, start time, responsible actor or roster and applicable session, membership and launch references. Active count SHALL equal list length. A group run SHALL register once. Existing taker metadata SHALL remain distinct from the current worker list. No independent attempt lifecycle is required.

#### Scenario: Parallel and repeated work

- **WHEN** a user takes a card, another agent takes it, and a three-agent Run starts
- **THEN** the card has three independently identifiable workers, including one shared group worker
- **AND** retries add no workers, while separate accepted starts have distinct IDs even for the same actor

#### Scenario: Reopen completed work

- **WHEN** a new start on Done succeeds
- **THEN** the card returns to In progress with a new worker and retains all prior results, links and launches
- **AND** a rejected start leaves the previous state untouched

### Requirement: Record one terminal outcome per worker

Each terminal operation SHALL append one immutable result with a nonblank summary, author or system attribution, worker provenance, time and outcome completed, failed or cancelled. It SHALL remove exactly that worker. The card SHALL enter Done only for completed with no workers remaining. All other outcomes SHALL leave it In progress. In progress with an empty list SHALL always mean stalled, regardless of cause.

#### Scenario: Success before failure

- **WHEN** the first of two workers completes and the last fails or is cancelled
- **THEN** both summaries appear once, the first completion leaves one active worker and the last leaves the card stalled

#### Scenario: Failure before success

- **WHEN** one worker fails and the last remaining worker completes
- **THEN** both outcomes are retained and the card is Done

#### Scenario: Retire irrelevant work

- **WHEN** a user takes a card and finishes its only worker with the summary "No longer relevant"
- **THEN** that text is the completed result and the card is Done without deletion or a new status

### Requirement: Context for later work

Each accepted start SHALL capture the current title and description plus prior results in commit order, oldest first, including failures and cancellations. Summaries SHALL carry outcome, time and attribution. Existing structured reports SHALL remain accessible separately. Legacy reports without a summary SHALL provide an identified reference. Later changes SHALL NOT rewrite this input.

#### Scenario: Work overlaps

- **WHEN** worker B starts before worker A publishes, and C starts after A publishes
- **THEN** only C's initial context includes A's result and B retains its original context
- **AND** explicit document attachments, chat transcripts and current task text remain distinct

#### Scenario: Long prior history

- **WHEN** the entire snapshot cannot fit in the model context
- **THEN** the agent receives a marked chronological suffix and can retrieve older pages from the same fixed snapshot through a scoped board tool
- **AND** the complete result history remains accessible to the user

### Requirement: Terminal signals in ordinary chats

The runtime SHALL attribute a definitive execution failure or cancellation only to affected active worker IDs. A normal successful reply SHALL leave work active until an explicit Finish. A group SHALL settle as a unit. Unrelated turns, individual contributor errors during continuing group work and session navigation SHALL NOT implicitly close workers.

#### Scenario: Several tasks share a chat

- **WHEN** a bound user input is cancelled while another task is linked to the same chat
- **THEN** the affected worker records one cancelled summary and the unrelated task remains unchanged

### Requirement: Finish through agent tools

On supporting servers project_board_take SHALL return the worker ID and starting context. project_board_inspect SHALL expose active workers and result access. project_board_finish SHALL require card_id, worker_id and nonblank summary. The bundled board, take and finish Skills SHALL explain identity selection, use of previous outcomes and concise reporting of work, checks, limitations and remaining follow-up.

#### Scenario: Ordinary conversation

- **WHEN** an agent replies, asks for input or ends a normal turn without calling finish
- **THEN** the worker remains active
- **AND** explicit finish closes only the identified eligible worker, preserving the distinction between its starter and the result author

#### Scenario: Missing or stale target

- **WHEN** an agent omits the summary, names another card's worker or tries to finish a worker already closed by a different operation
- **THEN** the call fails without appending a result or removing any other worker
