# Project kanban board Specification

## Purpose

Give project participants and agents a durable shared view of tasks and the actions available at each stage of work.

## Requirements

### Requirement: Project board lifecycle

Each project SHALL support one optional board independent of its directory. New and upgraded projects SHALL start with the board disabled. Disabling SHALL suspend board reads and writes and preserve all board data. Successful project deletion SHALL remove its board.

#### Scenario: Enable for the first time

- **WHEN** a participant enables the board on a directoryless project for the first time
- **THEN** it contains three empty columns ordered Backlog, In progress, Done

#### Scenario: Resume a board

- **WHEN** a populated board is disabled, the server restarts and the board is enabled again
- **THEN** the same column IDs and labels, cards, card IDs, states and takers are available

### Requirement: Card identity and workflow

Each card SHALL have a stable opaque ID, nonblank title, optional description and column, starting in Backlog. On task-result-history servers, each admitted human or agent Take, Take into chat or Run SHALL add one worker and enter In progress from any column. With task-relations, every fresh start requires all direct prerequisites in Done. Only the last successful finish moves work to Done. Legacy boards retain Backlog to In progress to Done with the original taker and participant finish rules.

#### Scenario: Shared work

- **WHEN** an agent takes a backlog card and another authorized participant finishes that sole worker with a summary
- **THEN** the card retains its ID, shows its original taker and appears in Done

#### Scenario: Unsupported move

- **WHEN** a participant requests completion directly from Backlog or a return from In progress to Backlog
- **THEN** the request fails and the card retains its previous state

#### Scenario: Retry a card creation

- **WHEN** a caller repeats the same creation request with the same creation identifier in a project
- **THEN** it receives the original card ID, while distinct creations may share a title

#### Scenario: An unfinished prerequisite

- **WHEN** an otherwise valid fresh start targets a card with an unfinished dependency on a task-relations board
- **THEN** admission fails with the blocking cards and preserves all prior work

### Requirement: Column labels and workflow description

Participants SHALL be able to rename each required column to a nonblank label. The board SHALL expose ordered stable column IDs, current labels and allowed transitions independently of the labels.

#### Scenario: Rename a populated column

- **WHEN** In progress is renamed to Building
- **THEN** its ID, cards and allowed moves are preserved and board reads show Building

### Requirement: Project-scoped HTTP access

Supporting servers SHALL advertise `project-kanban-board` and expose authenticated project-scoped board configuration, board and card reads, column renaming, card creation, taking and completion. Board operations SHALL inherit project access. All card reads and mutations SHALL verify project membership and board availability.

#### Scenario: Wrong project or disabled board

- **WHEN** a caller presents a card ID under another project or reads or mutates a card on a disabled board
- **THEN** no card data is disclosed or changed

### Requirement: Project-bound agent tools and guidance

Eligible turns on an enabled project board SHALL offer inspect, add, take and finish tools and their existing on-demand guides when installed. Interactive turns with one-use edit review SHALL also offer project_board_update and the installed editing guide. Guidance SHALL expose current labels and allowed moves. Tools SHALL operate only on the session's project.

#### Scenario: Load guidance after a rename

- **WHEN** an agent loads the board guide for a project whose In progress column was renamed
- **THEN** the guide and its referenced board context identify the renamed destination and the allowed next move using the same workflow as the tools

#### Scenario: Ineligible turn

- **WHEN** a turn has no stored project, belongs to a project with the board off, or runs with tools disabled
- **THEN** it receives no board tools or automatic board Skill offers

#### Scenario: No review channel

- **WHEN** a turn cannot request and receive an authenticated one-use review
- **THEN** it receives no edit tool or automatic editing Skill offer and other eligible board tools remain available

### Requirement: Dedicated project board view and card links

The WebUI SHALL provide project-level activation and show an enabled board in the session panel's board tab for sessions of that project, with its columns, cards and takers. Users SHALL be able to rename columns and add, take and finish cards from that tab. A card SHALL have a shareable session-scoped link that opens the named session with the board tab and that card selected. The WebUI SHALL also offer a full Board tab on the project page independent of session-panel support.

#### Scenario: Follow a durable link

- **WHEN** a participant opens a copied card link in a fresh browser view after a column rename and card move
- **THEN** the named session opens with the board tab on that card and shows the project's current state under normal access checks

#### Scenario: Unsupported server

- **WHEN** the connected server omits the board capability
- **THEN** the Projects UI continues to work without board controls or board requests

### Requirement: Board change events

Every successful board mutation SHALL record one durable `board.updated` event for the board's project in the same transaction as the mutation. Card creation, taking and finishing, column renaming, and board enabling or disabling SHALL each record an event. The event SHALL identify the project and SHALL NOT carry card or column data.

#### Scenario: A board tool changes the board

- **WHEN** a turn's board tool creates, takes or finishes a card, or renames a column
- **THEN** one `board.updated` event is recorded for the project and delivered to that session's open stream

#### Scenario: A rejected mutation records nothing

- **WHEN** a board mutation is rejected
- **THEN** no event is recorded

#### Scenario: Enabling and disabling the board

- **WHEN** a participant enables or disables the board
- **THEN** one `board.updated` event is recorded for the project

### Requirement: Card task type

Supporting boards SHALL expose a card's task type (`task`, `bug`, `feature`, `improvement`, plus `ideas` with `scenario-runs-ideas`, `review` with `scenario-runs-review` and `debate` with `scenario-runs-debate`). Users SHALL be able to specify type at creation and edit the type in any column. These edits SHALL preserve the card's identity, column, taker, existing sessions and history.

#### Scenario: Upgrade or omit the type

- **WHEN** an existing card is upgraded or a caller creates a card without a type
- **THEN** its type is `task` and history is empty

#### Scenario: Classify and reclassify

- **WHEN** a user starts a bug and changes its type to improvement while the session is active
- **THEN** the card shows improvement, and the active session continues unchanged

#### Scenario: Retry creation after an edit

- **WHEN** the original creation request is repeated after reclassification
- **THEN** the existing card is returned with its current type and no duplicate is created

#### Scenario: Invalid task type

- **WHEN** a caller supplies an unknown type
- **THEN** the request fails without changing the board

### Requirement: Launch behavior by task type

The server SHALL select launch behavior in code from the current card type. All four initial types SHALL use the same chat flow. For those four types, one confirmed agent SHALL start a regular chat and two to four SHALL start a group chat. Ideas, Review and Debate SHALL each start their fixed scenario with two to four confirmed memberships. The system SHALL neither persist a separate run mode nor accept one from clients.

#### Scenario: Ideas needs a group
- **WHEN** a user attempts to launch Ideas with one agent
- **THEN** confirmation is disabled and a direct request fails without side effects

#### Scenario: Same behavior across initial types

- **WHEN** a user launches each of `task`, `bug`, `feature` and `improvement` first with one agent and then with two
- **THEN** each type produces a regular chat followed by a group chat without a mode selection

#### Scenario: Outside membership bounds

- **WHEN** the selection contains zero or more than four agents
- **THEN** the UI prevents confirmation and the server rejects the launch without creating a session or history entry

### Requirement: Participant selection for one launch

Run SHALL start with current chat agents in order from the panel or an empty roster from the project. It SHALL allow additions and removals and preserve choices across type changes. For Ideas the picker SHALL require two to four members and offer an integer proposal limit of 1–10 per member, default three. Review SHALL require a holder and round limit in the picker. Debate SHALL offer a round limit of 1–10, default three, with two to four members. The card SHALL store no launch roster.

#### Scenario: Start from a single-agent session

- **WHEN** a user opens Run from a chat with one eligible agent
- **THEN** the user can confirm with that agent alone or add another agent to start a group chat

#### Scenario: Start from a group

- **WHEN** a user opens Run from a three-agent group, removes two members and confirms
- **THEN** a regular chat opens with the remaining agent and the source group is unchanged

#### Scenario: Abandon or repeat a launch

- **WHEN** a user cancels or completes a launch and opens Run on the same card from a different session
- **THEN** the new picker starts with that session's agents regardless of previous selections
- **AND** cancellation created no session or run

#### Scenario: Holder removed
- **WHEN** the user removes the selected holder from the Review roster
- **THEN** confirmation stays disabled until a remaining member is selected as holder

### Requirement: Review launch compatibility
Servers SHALL advertise `scenario-runs-review` only with `project-board-runs` and `scenario-runs-ideas`. Clients SHALL gate Review controls and requests on this capability. Review SHALL require a zero-based integer `holder_index` in the confirmed roster and accept integer `max_rounds` from 1 to 10, default 3. Both fields SHALL be Review-only. The holder and effective limit SHALL participate in replay comparison.

#### Scenario: Repeated agent
- **WHEN** two memberships share an agent ID and the user chooses index 1
- **THEN** only the second membership holds the draft

#### Scenario: Invalid configuration
- **WHEN** a Review launch has one member, a missing or invalid holder, an invalid limit or an Ideas proposal limit
- **THEN** the server rejects it without a session, turn, history entry or board event

#### Scenario: Retry with settings
- **WHEN** an accepted default launch is retried with the same ID and an explicit limit of three
- **THEN** the original run is returned and changing the holder or effective limit instead returns 409 project_board_run_conflict

#### Scenario: Ideas-only support
- **WHEN** the server advertises Ideas without Review
- **THEN** Ideas remains available and the client omits Review controls and fields

### Requirement: Debate launch compatibility
Servers SHALL advertise `scenario-runs-debate` only with `project-board-runs` and `scenario-runs-ideas`. Clients SHALL gate Debate controls and requests on this capability independently of Review. Debate SHALL accept an optional project reference and integer `max_rounds` from 1 to 10, default 3. Replay SHALL compare the effective limit and reference. Debate MUST reject holder and proposal settings.

#### Scenario: Ideas alone
- **WHEN** a server supports Ideas without Debate
- **THEN** the client offers Ideas and omits Debate

#### Scenario: Invalid launch
- **WHEN** a Debate launch specifies one participant, a holder, a proposal limit or an invalid round limit
- **THEN** no session, turn, history entry or board event is created and the request fails

#### Scenario: Replay
- **WHEN** the same launch is retried with explicit three after omitting the limit
- **THEN** the same session returns and changing the limit to four instead returns 409 project_board_run_conflict

#### Scenario: Reuse after deletion
- **WHEN** a completed Debate chat is deleted
- **THEN** its result remains readable from history and attachable to a later project run

### Requirement: Review source document
Review SHALL use the nonblank description at launch as the entire initial draft. An optional project result SHALL provide reference material only. Publication SHALL preserve the original card and make the final document available for later attachment.

#### Scenario: Reference alongside a draft
- **WHEN** the user launches Review with a description and an Ideas result
- **THEN** reviewers inspect the unchanged description with the Ideas result separately available

#### Scenario: Missing document
- **WHEN** the description is blank and an attachment is present
- **THEN** the UI prevents launch and the server rejects the request without side effects

### Requirement: User-initiated card run

Only an explicit human start SHALL create a run. The server SHALL validate board availability, access, nonblank description, current type and eligible memberships. Each run SHALL open a fresh project session with the confirmed members and send the unchanged description as the first user message, prefixed only when a Skill is requested. With task-result-history a run starts one worker in In progress. Legacy runs retain the column.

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

#### Scenario: One literal opening message

- **WHEN** the user requests a Skill for an ordinary single-agent run
- **THEN** one visible user message contains the request, a blank line and the complete original description, preserving whitespace
- **AND** command syntax, mentions and substitutions in the description are not interpreted by the composer

#### Scenario: No Skill selected

- **WHEN** a user confirms without a Skill
- **THEN** the first message and task context are identical to the existing launch flow

### Requirement: Durable card run history

Each accepted launch SHALL add one durable link to its session with the task type at creation. Users SHALL be able to open earlier chats from the card and launch again while a previous session is active. Later type edits SHALL apply only to subsequent launches. Ideas, Review and Debate history SHALL expose status and the completed result reference independently of chat availability. History SHALL survive restart and board disablement followed by re-enablement.

#### Scenario: Concurrent work across edits

- **WHEN** a user starts a bug with one agent, changes the card to a feature and starts again with two agents before the first answer completes
- **THEN** history links to two distinct sessions recording bug and feature respectively
- **AND** both sessions keep their original participants and continue independently

#### Scenario: Deleted chat

- **WHEN** a linked session is deleted
- **THEN** its history entry retains the original type and shows the chat as unavailable

### Requirement: Compatible board run operations

Supporting servers SHALL advertise `project-board-runs` and expose project-scoped card edits, run creation and history through HTTP. Each successful edit or new launch SHALL record one durable `board.updated` event. Retrying the same launch identifier and input SHALL return the original result without repeating any side effects.

#### Scenario: Lost response

- **WHEN** a client retries an accepted launch after losing the response
- **THEN** it receives the same session reference with no extra message, run or event

#### Scenario: Older server

- **WHEN** the capability is absent
- **THEN** the WebUI keeps existing board actions available and omits new fields, controls and requests

### Requirement: Scenario launch compatibility
Servers SHALL advertise `scenario-runs-ideas` only alongside `project-board-runs`. Clients SHALL gate Ideas, limit and attachment controls and requests on support. The server SHALL reject invalid limits and limits on ordinary runs. The effective limit and optional result reference SHALL participate in launch replay comparison.

#### Scenario: Changed configuration on retry
- **WHEN** a client repeats an accepted launch ID with a different limit or input document
- **THEN** the server returns 409 project_board_run_conflict without starting more work

#### Scenario: Older server
- **WHEN** only project-board-runs is advertised
- **THEN** the original four types and launch payloads remain available without scenario requests

### Requirement: Attach a saved project result
Users SHALL be able to browse completed documents across the enabled project board and explicitly attach one to any later card run in that project. The server SHALL validate access and snapshot the document as separate input without changing the first message or card. Documents SHALL survive source chat deletion and be removed with the project.

#### Scenario: Cross-card reuse
- **WHEN** a user attaches an Ideas result from another card to a bug run after deleting the original chat
- **THEN** the new participants receive the saved result alongside the unchanged bug description and no source transcript

#### Scenario: Unavailable input
- **WHEN** a launch references a missing, incomplete, inaccessible or foreign project result
- **THEN** it fails without disclosing the source or creating any session, turn, run or board event

### Requirement: Full project board

The Board tab SHALL show all three columns side by side in workflow order with current labels, counts, rename controls and compact cards. The board SHALL scroll horizontally when needed. Users SHALL be able to create a card in Backlog, use allowed Take and Finish actions and, where supported, change type and invoke Run. The session panel SHALL keep its compact view and offer a link to the corresponding full board or card.

#### Scenario: First task

- **WHEN** a project with an enabled board has no sessions
- **THEN** its empty columns and creation action are usable without creating a conversation
- **AND** creating a task updates Backlog and its count

#### Scenario: Work from the board

- **WHEN** a user takes a backlog card and later finishes it
- **THEN** its column, taker and column counts reflect each accepted action
- **AND** only server-allowed transitions are offered, without drag and drop

### Requirement: Inline project cards

A project card SHALL show a type icon when known, title, up to three description lines initially and taker when present. Users SHALL expand long descriptions and launch history in place. Take or Finish and Run SHALL be direct icon actions when applicable. The menu SHALL offer Copy link and supported type editing. Viewing a task SHALL require no dialog, drawer or separate page.

#### Scenario: Share the project card

- **WHEN** a user follows a project card link after a move between columns
- **THEN** the project Board reveals and focuses that card in its current column without opening a session
- **AND** unavailable cards show an error with a route back to the board

#### Scenario: Launch eligibility

- **WHEN** a supported card lacks a nonblank description
- **THEN** Run is disabled with an explanation, preserving existing launch rules

### Requirement: Inline collection previews in both board views

Project and Session board cards SHALL show Results with up to three newest result sheet icons followed by up to three newest output paperclips when preview data is available. Each group SHALL show its own visible + immediately after its icons only when its total exceeds three. Inputs SHALL remain in Artifacts. Icons and overflow controls SHALL have native titles, accessible names and keyboard hints. Each + SHALL identify the collection and hidden count to assistive technology and in its hint.

#### Scenario: Two results and three documents

- **WHEN** two results together publish three outputs
- **THEN** the collapsed card shows two sheets and three paperclips without overflow controls
- **AND** sheet hints include available attribution, localized time and summary excerpt with outcome fallback, and paperclip hints identify change, document and applicable selector

#### Scenario: Only one group overflows

- **WHEN** four results publish exactly three outputs
- **THEN** a single + appears between sheets and paperclips
- **WHEN** two results publish four outputs
- **THEN** a single + follows the paperclips

#### Scenario: Both groups overflow

- **WHEN** four results publish five outputs
- **THEN** three sheets, a text +, three paperclips and an output + appear in that order
- **AND** the text + toggles only the complete list of result texts with attribution and outcome
- **AND** the output + toggles only published artifacts with their owning result identifiable
- **AND** both lists can remain open and closing either preserves the other and Sessions

### Requirement: Navigate individual results and full history

The Results label SHALL toggle complete existing inline history including output links, reports and produced tasks. A sheet SHALL open history at its exact result. An available paperclip SHALL open the exact OpenSpec selection in the current host with Back support. Filtered lists SHALL support the entire paged collection. Collapsed cards SHALL NOT fetch history per card.

#### Scenario: Reach an older output

- **WHEN** the output list is expanded and the next history page contains no outputs
- **THEN** later outputs remain reachable until pagination ends and only published links appear
- **AND** unavailable and ambiguous targets are explained and disabled

#### Scenario: Keyboard navigation

- **WHEN** a user activates a sheet by keyboard
- **THEN** its result receives focus after loading and the full history remains navigable
- **AND** collapsing returns focus to a visible control

#### Scenario: Older provider

- **WHEN** preview data is absent
- **THEN** existing count and on-demand history remain available without fabricated icons or totals
- **AND** missing output support does not hide supported sheet previews

### Requirement: Linked sessions on project cards

With task-session-links or legacy summaries, both views SHALL show a Sessions toggle, up to three session icons and a separate + for overflow. Available icons SHALL link to chats with title and localized association time in native and accessible hints. Unavailable icons SHALL be muted disabled buttons with both hints. Running and waiting indicators SHALL match the sidebar and refresh while visible and on return.

#### Scenario: Identify the taker

- **WHEN** a card has a taker
- **THEN** the footer shows the taker icon before linked sessions and any overflow control
- **AND** human and agent takers have distinct icons with native title and accessible hints
- **AND** an agent hint uses the agent name when available and a generic agent label otherwise

#### Scenario: Many sessions

- **WHEN** five sessions are linked including an older session waiting for input
- **THEN** the three displayed slots prioritize waiting, then running, then other sessions and the card shows + with a hint identifying two hidden sessions
- **AND** opening the session + reveals the complete linked conversations inline with their origins when supported, retaining access to separate newest-first launch history, unavailable entries and supported results

#### Scenario: No preview data

- **WHEN** the server supports runs without summaries
- **THEN** cards offer history on demand without fabricating counts or loading every card's history
- **AND** a known zero count shows no session icons

### Requirement: Shared Run dialog

Both board views SHALL open the same modal launch form with the card identity, participant and role controls, supported scenario options, saved inputs, validation and error handling. Confirmation SHALL require a valid roster. Successful launch SHALL open the returned session. The card itself SHALL remain outside the dialog.

#### Scenario: Launch from a project

- **WHEN** a user opens Run with no current conversation
- **THEN** no agents are preselected and confirmation is disabled until the required choices are valid
- **AND** confirming once starts the selected task and navigates to its session

#### Scenario: Dismiss or retry

- **WHEN** a user cancels before submission or presses Escape in the idle dialog
- **THEN** the invoking board, scroll position and focus are restored without a launch
- **WHEN** a launch fails
- **THEN** the dialog retains editable choices and allows safe retry without duplicate work

### Requirement: Agent-selected type on creation

`project_board_add` SHALL accept optional `task_type` using the same supported types and capability rules as HTTP creation. Omission SHALL mean task. Creation SHALL retain existing authorization and retry rules without introducing an edit approval.

#### Scenario: Create and retry

- **WHEN** a tool creates a bug and repeats the same creation ID and inputs
- **THEN** both calls identify one backlog card of type bug
- **AND** changing only the effective creation type with that ID yields a creation conflict

#### Scenario: Unsupported type

- **WHEN** a requested type is unknown or its scenario capability is absent
- **THEN** creation and editing reject it before mutation or an approval prompt

### Requirement: Propose a scoped card edit

`project_board_update` SHALL require nonblank card_id and reason and at least one effective change among title, description and task_type. Title MUST be nonblank text, description text or null to clear, and task_type a supported type. Omitted fields SHALL be preserved. Unknown fields SHALL be rejected. Valid calls SHALL request one-use review before changing the card.

#### Scenario: Partial edit in any column

- **WHEN** the user approves a fresh description-only proposal in Backlog, In progress or Done
- **THEN** only the description changes, retaining identity, title, type, column, taker, earlier sessions, launch inputs and results
- **AND** reason remains in the review record and never becomes card content

#### Scenario: Invalid proposal

- **WHEN** a call is empty, unchanged, malformed, targets an inaccessible card or supplies an extra field such as confirmed
- **THEN** it fails without a pending request, board change or event

### Requirement: Board editing guidance

The bundled editing-project-board-card Skill SHALL instruct agents to inspect the current card, preserve unrelated requirements, send only changed fields and summarize the relevant dialogue as a short explanatory phrase in the user's language for reason. The board overview and creation guides SHALL explain edit eligibility and supported type selection respectively.

#### Scenario: Respect user control

- **WHEN** the agent loads editing guidance
- **THEN** it explains that chat assent cannot authorize writes, denial ends that attempt and a conflict requires rereading and reconsidering before a fresh proposal
- **AND** it discourages repeating denied requests without new user direction

### Requirement: Take into chat from the compact board

The compact session board SHALL offer Take into chat as the leftmost card action in the current project's eligible chat, using a left-pointing version of the Take icon, a title and an accessible name. It SHALL work from card rows and details without opening the Run dialog. The full project board SHALL omit it.

#### Scenario: Bypass a draft

- **WHEN** the user activates Take into chat with text or attachments in the composer
- **THEN** only the card text is submitted and the draft survives success and failure
- **AND** the chat shows the accepted user message once and displays its response through the normal turn flow

#### Scenario: Unavailable action

- **WHEN** the server lacks support or the session is ineligible
- **THEN** no actionable shortcut or client-side combination of Take and Send is offered
- **AND** existing Take, Finish and Run semantics remain unchanged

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

Each accepted start SHALL capture the current title and description plus prior results in commit order, oldest first, including failures and cancellations. Summaries SHALL carry outcome, time and attribution. Starts SHALL capture supported task relations and artifact references without linked content. Existing structured reports SHALL remain accessible separately. Legacy reports without a summary SHALL provide an identified reference. Later changes SHALL NOT rewrite this input.

#### Scenario: Work overlaps

- **WHEN** worker B starts before worker A publishes, and C starts after A publishes
- **THEN** only C's initial context includes A's result and B retains its original context
- **AND** explicit document attachments, chat transcripts and current task text remain distinct

#### Scenario: Long prior history

- **WHEN** the entire snapshot cannot fit in the model context
- **THEN** the agent receives a marked chronological suffix and can retrieve older pages from the same fixed snapshot through a scoped board tool
- **AND** the complete result history remains accessible to the user

#### Scenario: Follow references selectively

- **WHEN** the card derives from a result of another card and a new worker starts
- **THEN** the worker receives source card and result references alongside its own normal history, without the source summary, transcript or recursive expansion
- **AND** changing links later leaves the admission snapshot and literal first message unchanged

#### Scenario: Start with artifact references

- **WHEN** a fresh Take, Take into chat or Run starts a worker with linked inputs and earlier results
- **THEN** the starting context captures the input references and each included prior result's output references separately, with no linked document bodies
- **AND** a later detach or archival leaves this snapshot and the opening message untouched while live inspection reports current targets

### Requirement: Terminal signals in ordinary chats

The runtime SHALL attribute a definitive execution failure or cancellation only to affected active worker IDs. A normal successful reply SHALL leave work active until an explicit Finish. A group SHALL settle as a unit. Unrelated turns, individual contributor errors during continuing group work and session navigation SHALL NOT implicitly close workers.

#### Scenario: Several tasks share a chat

- **WHEN** a bound user input is cancelled while another task is linked to the same chat
- **THEN** the affected worker records one cancelled summary and the unrelated task remains unchanged

### Requirement: Finish through agent tools

On supporting servers project_board_take SHALL return the worker ID and starting context. project_board_inspect SHALL expose active workers and result access. project_board_finish SHALL require card_id, worker_id and nonblank summary. With task-artifact-references it SHALL accept optional output links for that result. The bundled board, take and finish Skills SHALL explain identity selection, use of previous outcomes and concise reporting of work, checks, limitations and remaining follow-up.

#### Scenario: Ordinary conversation

- **WHEN** an agent replies, asks for input or ends a normal turn without calling finish
- **THEN** the worker remains active
- **AND** explicit finish closes only the identified eligible worker, preserving the distinction between its starter and the result author

#### Scenario: Missing or stale target

- **WHEN** an agent omits the summary, names another card's worker or tries to finish a worker already closed by a different operation
- **THEN** the call fails without appending a result or removing any other worker

#### Scenario: Publish outputs on completion

- **WHEN** an eligible agent finishes a worker with a summary and valid OpenSpec references
- **THEN** the links are committed atomically with that result and do not change input attachments or existing terminal transition rules
- **AND** omitting artifacts preserves the existing Finish flow

### Requirement: Request one attached Skill in the shared Run dialog

On task-run-skill servers both board views SHALL offer an optional searchable Skill picker for exactly one agent on task, bug, feature and improvement. It SHALL default to None for each new launch, show only effectively attached choices for the project, agent and selected session roles, distinguish same-name choices and show the selected description. Group runs and Ideas, Review and Debate SHALL keep their existing controls and omit the selection.

#### Scenario: Change participants or roles

- **WHEN** the user changes the agent or session roles while a choices request is in flight
- **THEN** the dialog discards obsolete responses and prevents submission of an unverified choice
- **AND** switching to a group or scenario clears the selection without altering the chosen participants

#### Scenario: Choose a Skill from either board

- **WHEN** a user selects a Skill and confirms a valid single-agent run from Project view or Session view
- **THEN** the new chat opens with the Skill request and the same card can subsequently run with None or another Skill
- **AND** the original conversation, agent configuration and card content remain unchanged

#### Scenario: Unavailable selection

- **WHEN** selection becomes invalid or choices cannot be refreshed
- **THEN** the user can retry or explicitly choose None without silently launching a different request
- **AND** a plain launch with no selection does not depend on a successful choices read

#### Scenario: Older server

- **WHEN** the server lacks task-run-skill
- **THEN** the dialog makes no choices request, offers no picker and uses the existing launch payload

### Requirement: Skill request remains ordinary conversation text

A selected Skill SHALL affect the visible opening user message and launch provenance only. The agent SHALL retain its ordinary Skill catalog, permissions, tool access and discretion to call load_skill. Selection alone SHALL NOT force a load, inject instructions into later turns, pin a Skill during compaction or grant extra access. Actual loads SHALL follow ordinary participant retention rules. Existing task history and direct relation references SHALL follow their usual context rules.

#### Scenario: Continue with another Skill

- **WHEN** the initial message requests Explore and a later turn calls for Propose
- **THEN** the agent can use any normally available Skill, including Propose, without a mode change or special override
- **AND** no launch-specific instruction is reapplied after compaction or restart

#### Scenario: Requested and loaded Skills differ

- **WHEN** Run requests Explore but the agent actually loads only Propose
- **THEN** later turns including after compaction retain Propose while eligible and do not automatically load Explore
- **AND** launch history continues to record Explore as requested

#### Scenario: No load

- **WHEN** the initial message requests a Skill and the agent never loads it
- **THEN** later prompts contain no automatically restored body for that request

### Requirement: Preserve the requested Skill in history

Run and result history SHALL identify the requested Skill by its launch-time name and qualified reference, independently of actual tool calls. Both board views SHALL show the captured name with the corresponding launch and terminal outcome when present. Plain launches, older records and unrelated workers SHALL show no inferred Skill.

#### Scenario: Concurrent runs and later changes

- **WHEN** two runs on one card request different Skills and end in reverse order
- **THEN** each result retains its own request even after rename, removal, restart or deletion of the conversation
- **AND** completed, failed and cancelled outcomes use the same association

#### Scenario: No tool call

- **WHEN** the agent never loads the requested Skill or loads another Skill
- **THEN** history still identifies what the user requested and makes no claim that it was executed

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
