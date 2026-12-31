# chat-commands Specification

## Purpose

Defines how a session discovers reusable prompts and invokes harness actions through structured or slash-prefixed input.

## Requirements

### Requirement: Session commands have a structured invocation

The harness SHALL offer command discovery and invocation for an eligible session and caller. Structured invocation takes a case-sensitive name without a leading slash and an argument string. Text submission through the command-aware entry point SHALL dispatch to the same operation. Both forms SHALL use the session's current agent, eligible workspace, and stored project.

#### Scenario: Equivalent invocations

- **WHEN** a caller submits `/search release notes` or invokes `search` with the argument string `release notes` under the same session context
- **THEN** both forms run the same search action with the same query and result shape

#### Scenario: Slash parsing and escaping

- **WHEN** the first character is `/` and a command name immediately follows
- **THEN** the harness uses the first whitespace-delimited token as the name and the remainder after the separating whitespace as arguments
- **WHEN** the input begins with `//`
- **THEN** the harness removes one slash and submits the text as an ordinary user message without parsing it again
- **WHEN** the input is a bare slash, a slash followed immediately by whitespace, or text whose first character is something other than a slash
- **THEN** ordinary message handling applies

#### Scenario: Unknown command

- **WHEN** a caller invokes an unknown or unavailable command name
- **THEN** the harness returns an unknown-command error that identifies the name and points to `help`
- **AND** it starts no model turn and appends no ordinary user message

### Requirement: The catalog exposes the effective commands and their origins

The catalog SHALL return one effective entry per name with its kind, origin and optional description. Templates SHALL resolve by name in project, workspace, global, and built-in order. The system names `compact`, `search`, and `help` SHALL be reserved and report system origin.

#### Scenario: Context limits a command source

- **WHEN** two sessions share an agent but have different projects
- **THEN** each catalog uses its own eligible project directory and neither sees the other's project commands
- **AND** a missing project directory falls back to the eligible workspace, global and built-in layers

#### Scenario: A template shadows another template

- **WHEN** an eligible workspace and project define the same name
- **THEN** the catalog and invocation use the project definition and its origin
- **AND** removing that file exposes the workspace definition on the next resolution

#### Scenario: A template uses a reserved name

- **WHEN** a project defines a template named `help`
- **THEN** the catalog lists the harness action for `help` and invoking it runs that action

### Requirement: Command templates are trusted OpenCode-style Markdown files

The harness SHALL discover UTF-8 Markdown command files from eligible command directories and apply the same directory trust policy and containment rules used by disk Skills. The relative path without the Markdown extension supplies the name, the trimmed body supplies the template, and optional YAML frontmatter supplies the description.

#### Scenario: Nested template

- **WHEN** an eligible command directory has `team/review.md` with a description in its frontmatter
- **THEN** the catalog lists `team/review` with that description and origin

#### Scenario: Ineligible file

- **WHEN** trust is disabled, a command file escapes its source root, or a command file is malformed
- **THEN** the file is unavailable for discovery and invocation
- **AND** eligible lower-priority definitions can still supply that name

### Requirement: Templates expand arguments into an ordinary user turn

The harness SHALL expand `$ARGUMENTS` with the argument string and numbered placeholders with quote-aware positional arguments. The highest numbered placeholder SHALL consume the rest of the positional arguments and missing positions SHALL expand to empty text. A template without placeholders SHALL append nonblank arguments after a blank line. Expansion SHALL be single-pass.

#### Scenario: Positional expansion

- **WHEN** the template is `Review $1 for $2.` and the arguments are `src/api.py "error handling" and logging`
- **THEN** the harness submits `Review src/api.py for error handling and logging.` as a user message using the session's existing agent settings

#### Scenario: No secondary evaluation

- **WHEN** a template or its arguments contains shell substitution syntax or argument text includes a slash command or another placeholder
- **THEN** expansion does not execute a shell, dispatch another command, or reinterpret inserted arguments
- **AND** template metadata cannot change the session agent or model

### Requirement: System actions return durable harness results

A system action SHALL run without its own inference request. The harness SHALL persist accepted system-action outcomes as structured session history events, including the command name, origin, outcome, and displayable result or safe failure details. These events SHALL remain outside ordinary messages and model context.

#### Scenario: Help lists the effective catalog

- **WHEN** a caller invokes `help` without arguments
- **THEN** the result lists the effective commands and their origins for the current session
- **AND** the stored event and returned result describe the same catalog

#### Scenario: Search delegates to existing search

- **WHEN** a caller invokes `search` with a nonblank query
- **THEN** the harness queries all available existing search sources the caller is permitted to read
- **AND** the initial memory provider uses existing all-memory query behavior, excludes deleted entries, and returns bounded results with their source
- **AND** an empty result is distinguishable from an unavailable or failed search

#### Scenario: Invalid arguments

- **WHEN** a caller invokes `search` with a blank query or passes nonblank arguments to `help` or `compact`
- **THEN** the harness returns usage guidance before performing the action

### Requirement: Explicit compaction reduces the active session context

On `compact`, the harness SHALL deterministically summarize an older prefix of committed conversation and retain a recent suffix of complete exchanges. It SHALL save the result under the memory compaction rules before publishing the new context. Original messages SHALL remain available in session history.

#### Scenario: Next turn uses the compacted context

- **WHEN** a session with reducible history successfully compacts
- **THEN** subsequent model turns use a compact summary followed by the retained recent exchanges and later messages
- **AND** the command outcome identifies the compaction and memory-save disposition

#### Scenario: No reducible activity

- **WHEN** there is no older context to reduce, including a repeat invocation without newly eligible history
- **THEN** the harness returns a no-op outcome without creating another summary or memory write

#### Scenario: Compaction cannot complete safely

- **WHEN** a turn is active or awaiting user input, or required memory persistence fails
- **THEN** compaction does not publish a new context boundary
- **AND** the caller receives a safe explanation

### Requirement: HTTP exposes the effective session command catalog

Implementations supporting HTTP session commands SHALL advertise `session-commands` in `getInfo`. Authenticated `listSessionCommands` at `GET /v1/sessions/{session_id}/commands` SHALL provide the caller's effective commands in name order with standard cursor pagination. Each entry SHALL include `name`, `description`, `kind` (`system` or `template`), nullable `argument_hint`, and `source` (`system`, `project`, `workspace`, `global`, or `built-in`).

#### Scenario: Catalog follows session context

- **WHEN** a caller lists commands for a session with a project template shadowing a workspace template
- **THEN** the catalog lists one entry for that name with project source and the project's metadata
- **AND** another project's private command and host filesystem paths are absent

#### Scenario: Catalog describes command arguments

- **WHEN** a caller lists commands
- **THEN** `search` has a query hint and `help` and `compact` have a null hint
- **AND** each template has a hint reflecting how its argument string or positional placeholders are used

#### Scenario: Session is inaccessible

- **WHEN** an authenticated caller lacks access to the requested session
- **THEN** discovery, invocation, history and the session stream return `404 session_not_found`

### Requirement: HTTP accepts structured command invocations

`invokeSessionCommand` at `POST /v1/sessions/{session_id}/commands` SHALL accept a strict JSON object with a required case-sensitive `name` and optional string `arguments` defaulting to the empty string. Accepted invocations SHALL return `202` with a stable invocation ID, the command identity, and a discriminator indicating whether the receipt carries a normal `Turn` or identifies a system action.

#### Scenario: Invoke a nested command

- **WHEN** a caller submits the name `team/review` and an argument string
- **THEN** the same template and argument grammar apply as for `/team/review` with those arguments
- **AND** the receipt identifies the invocation and the created turn, and the Location header points to that turn

#### Scenario: Invoke a system action

- **WHEN** a caller submits `help` without arguments
- **THEN** the receipt identifies a system invocation and the session stream reports its result
- **AND** no inference turn or ordinary user message is created

### Requirement: Rejected HTTP invocations return problem documents

HTTP command input SHALL use `application/problem+json` for rejection before admission. Rejected commands SHALL create no invocation, model turn, or ordinary message.

#### Scenario: Name is unknown or unavailable

- **WHEN** a syntactically valid name has no callable command in the authorized session context
- **THEN** the response is `404 command_not_found` with guidance to discover commands
- **AND** the response does not reveal whether the name exists in another context

#### Scenario: Arguments are invalid

- **WHEN** the request is malformed, `search` has a blank query, or `compact` or `help` receives a nonblank argument
- **THEN** the response is `400 validation_error` with safe usage guidance for an argument error

#### Scenario: Session is busy

- **WHEN** a compact request conflicts with an active or awaiting-input turn, or a turn or compact request conflicts with an active compaction
- **THEN** the conflicting request returns `409 session_busy`
- **AND** the problem carries the active turn ID when the blocker is a turn

### Requirement: Session SSE reports command invocations and outcomes

`streamSessionEvents` SHALL carry `command.invoked` for each admitted invocation and `command.completed` or `command.failed` for each system action. Events SHALL identify the session, invocation, and command. A system invocation starts `running` and has one terminal state, `done` or `failed`. A template invocation SHALL link its turn and user message. Command events SHALL be available independently of change-plan review support.

#### Scenario: Observe compaction progress

- **WHEN** a client follows the session stream during an admitted compaction
- **THEN** the stream publishes the running invocation before its terminal outcome
- **AND** a successful outcome reports the compaction result and memory disposition when applicable, including a distinct no-op result for irreducible history
- **AND** a failed outcome provides a safe failure code and detail

#### Scenario: Display search results

- **WHEN** an authorized search completes
- **THEN** its typed result carries bounded hits with source, record ID, scope, excerpt text, and a truncation flag
- **AND** an empty result carries an empty hit list and is distinct from unavailable or failed search

#### Scenario: Resume an interrupted subscription

- **WHEN** a client reconnects using a retained `Last-Event-ID`
- **THEN** events after that cursor replay in session order with stable SSE IDs across commands and any authorized change-plan events
- **AND** an expired cursor returns `410 events_expired`

### Requirement: Session history preserves command provenance and outcomes

`listSessionCommandInvocations` at `GET /v1/sessions/{session_id}/commands/invocations` SHALL expose cursor-paginated durable command history in admission order with invocation IDs and current outcomes. A template's expanded text SHALL be the stored user message and SHALL carry optional command provenance visible through `listMessages`. System actions SHALL remain outside the model transcript.

#### Scenario: Read template provenance after the turn

- **WHEN** a client reads messages and command history after a template turn
- **THEN** the user message contains the expansion and identifies the original command and invocation
- **AND** the invocation links to the same turn and message and expansion is evaluated only once

#### Scenario: Recover outcomes after replay expiry

- **WHEN** a client has no retained stream cursor and reads command history
- **THEN** it can recover accepted invocations and the available results, including results already stored before HTTP support
- **AND** a system action interrupted by a restart reaches a terminal failure unless its outcome was already committed

#### Scenario: Search result access has changed

- **WHEN** a caller who can read the session lacks current access to the originating result resource
- **THEN** live SSE, SSE replay, and history omit the protected payload and present a safe unavailable result for that viewer
- **AND** command arguments are not exposed in command events or command history

### Requirement: Persist template invocation display metadata
New template turns SHALL persist the command line and display annotations with the expanded user message at admission. Authorized message history SHALL expose this metadata as an optional addition to template provenance. The annotations SHALL identify inserted argument spans and the positions for display markers when invoked without arguments.

#### Scenario: Preserve the submitted line
- **WHEN** command-aware input admits a template invocation with quotes, whitespace, or non-ASCII arguments
- **THEN** message history returns the exact submitted command text and the argument locations corresponding to the final stored prompt
- **AND** the stored user text and the prompt used by inference contain only the normal template expansion

#### Scenario: Structured invocation has no typed command line
- **WHEN** a caller admits a template using a structured name and argument string
- **THEN** message history returns the equivalent slash line using that name and argument string, along with the same expansion annotations

#### Scenario: Expand without arguments
- **WHEN** a template is admitted with absent or whitespace-only arguments
- **THEN** the metadata identifies every argument placeholder position, or the normal argument append position when the template contains no placeholders
- **AND** display markers appear only in the presentation and are omitted from the stored prompt

#### Scenario: Read older messages or other command surfaces
- **WHEN** message history contains a template message predating the display metadata
- **THEN** its original provenance and expanded text remain readable with display metadata omitted
- **AND** command invocation history, command events, and invocation receipts continue to omit raw command arguments and the original template command line

### Requirement: Compact the acting participant's context
Explicit compaction SHALL use the same participant view as generation for summary input and before-and-after context size comparisons. It SHALL preserve complete exchanges and keep boundary IDs and memory coverage positions tied to the original committed transcript. Eligible loaded Skills SHALL survive independently of summary text. Count them once on both sides. Unaffected single-agent outcomes SHALL remain unchanged.

#### Scenario: Summarize a projected prefix
- **WHEN** an older prefix includes a user's input and another agent's visible reply, reasoning and private tool activity
- **THEN** the summarizer receives attributed incoming text and no private activity from that agent
- **AND** increasing only the size of that private activity cannot make the context reducible

#### Scenario: Retain the original boundary
- **WHEN** filtering or grouping changes the number of messages in the view
- **THEN** a successful compaction records the original last covered message ID and source positions
- **AND** replay shows the summary once followed by the retained view without splitting a tool exchange

#### Scenario: Load before the boundary

- **WHEN** a successful load falls entirely inside the removed prefix and the same participant continues after two successive compactions and restart
- **THEN** the next request contains the full eligible current body exactly once even if the summary never mentions it
- **AND** the removed exchange stays outside replay and the retained body is not inserted into the summary or persistent memory

#### Scenario: Load on both sides

- **WHEN** a Skill was loaded before the boundary and loaded again in the retained suffix
- **THEN** the projected request contains one copy, complete suffix exchanges and no invented tool results
- **AND** the participant's retained instructions remain independent of other participants' checkpoints

#### Scenario: No real reduction

- **WHEN** the candidate context including retained instructions is no smaller than the current projection
- **THEN** compaction remains a no-op and does not drop instructions to make the candidate fit

### Requirement: Participant checkpoint publication
Explicit compaction SHALL read and replace only the acting participant's summary and boundary, committing them with the success event. It SHALL retain the session reservation rules, original transcript, memory coverage and single-agent outcomes.

#### Scenario: Continue a compacted chat
- **WHEN** compaction succeeds and the agent continues
- **THEN** the model sees that participant's summary and retained suffix and no other participant's checkpoint changes

#### Scenario: Publication fails
- **WHEN** a checkpoint cannot commit with its success event
- **THEN** the previous summary and boundary remain in effect and no success is reported
