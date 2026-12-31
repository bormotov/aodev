# agent-loop Specification

## Purpose

Defines the vocabulary and behaviour of an agent turn: the domain objects exchanged between
components, the interfaces the loop drives, the event stream a turn produces, and how turns fail.

## Requirements

### Requirement: A turn emits a typed event stream with exactly one terminal event

Running a turn SHALL produce an ordered stream of typed events. The stream MUST end with exactly one
terminal event: `TurnFinished` on success or `TurnFailed` on failure. No event may follow the terminal
event.

#### Scenario: Successful turn

- **WHEN** a turn completes with a text reply
- **THEN** the stream contains a `TurnStarted` event and ends with exactly one `TurnFinished` event
- **AND** no `TurnFailed` event is emitted

#### Scenario: Failed turn

- **WHEN** a turn cannot complete
- **THEN** the stream ends with exactly one `TurnFailed` event carrying a reason and detail
- **AND** no `TurnFinished` event is emitted

### Requirement: The prompt is built from the agent, recalled memory and session history

At turn start the harness SHALL resolve current agent settings and effective Skills once, append user input and compute any enabled digest once. Shared assembly SHALL order agent instructions and Skill metadata (names, descriptions, origins), the nonempty transient system digest, then participant context. Only successfully loaded, eligible Skill bodies SHALL be included. The same effective set SHALL serve on-demand loading.

#### Scenario: Prompt composition

- **WHEN** a turn starts with attached Skills and eligible entries that fit the enabled digest
- **THEN** the harness reads contextual memory once, independently of the new user message's text
- **AND** the prompt begins with the agent system prompt and Skill names, descriptions, and origins, followed by one system message containing the escaped digest with scope and available source information
- **AND** the prompt then contains the active conversation context ending with the new user message
- **AND** Skill bodies are available on demand

#### Scenario: Multi-turn history growth

- **WHEN** a second turn runs in the same session without a committed compaction
- **THEN** its prompt contains the full participant-visible history in order, including user and assistant messages from the first turn before the new user message
- **AND** its digest reflects eligible memory as of the second turn's read

#### Scenario: Recall succeeds, including an empty result

- **WHEN** the enabled digest read succeeds
- **THEN** the recall event identifies that implementation with kind `memory` and the same opaque ID across turns and restarts
- **AND** an empty digest adds no prompt section
- **AND** the recall creates no transcript message or participant

#### Scenario: Memory changes during a turn

- **WHEN** memory changes after the digest is prepared and a tool call leads to a subsequent model request
- **THEN** the subsequent request uses the same digest without reading memory again
- **AND** reconnecting to the event stream for the same turn does not rebuild the digest

#### Scenario: Digest is disabled

- **WHEN** the effective digest budget is zero
- **THEN** the harness skips the automatic memory read, emits no successful recall event, and adds no digest section
- **AND** configured and available explicit memory tools can still run

#### Scenario: Agent instructions are empty

- **WHEN** the resolved system prompt is empty
- **THEN** the turn omits the agent instruction message and still includes any attached Skill summaries, a nonempty digest if available, and the active conversation context in order

#### Scenario: No Skills are attached

- **WHEN** the resolved agent configuration contains no Skills
- **THEN** the prompt contains no Skill summary and otherwise retains existing prompt composition

#### Scenario: The model loads a Skill body

- **WHEN** the model requests an attached Skill's instructions through the implementation-defined loading mechanism
- **THEN** it receives the winning definition's body resolved for this turn and previously unloaded Skills remain metadata-only

#### Scenario: Agent changes during a running turn

- **WHEN** an agent, attached Skill record, or disk Skill file changes after the turn resolves its configuration
- **THEN** the turn continues using its already resolved settings and Skill values
- **AND** a subsequent turn resolves the changed values

#### Scenario: A request names an unavailable Skill

- **WHEN** the model requests a Skill outside this turn's effective attached set
- **THEN** the loading mechanism returns a tool error and exposes no Skill body

#### Scenario: Resume after compaction

- **WHEN** a turn starts in a reopened session with a committed compaction
- **THEN** its prompt contains the compact summary as untrusted historical data and retained exchanges after the boundary before the new user message
- **AND** the original covered messages remain in the transcript and system-action events stay out of the prompt

### Requirement: Turn recall uses one shared default memory scope

Automatic turn recall SHALL use relevant scope for every session. Its context SHALL use the stored session project ID and that project's owning workspace, or the active configured workspace for projectless sessions, along with the resolved turn agent ID and the persisted user message author ID. Missing IDs SHALL remain absent. Project membership SHALL survive missing or unavailable project directories.

#### Scenario: Default recall for a project session

- **WHEN** the enabled digest is built for a project session
- **THEN** the read uses the stored project ID, its owning workspace ID, and the resolved agent and user IDs in relevant mode

#### Scenario: The configured default is all-memory

- **WHEN** an explicit memory search uses all-memory mode during a turn
- **THEN** the search can consider all memory under the explicit search rules
- **AND** the automatic digest uses relevant scope

#### Scenario: Projectless turn with project scope configured

- **WHEN** the enabled digest is built for a projectless session in a configured workspace
- **THEN** the read uses the active workspace, agent, and user IDs and no project ID

#### Scenario: A project's directory is unavailable

- **WHEN** the enabled digest is built for a session whose project still exists but has no usable directory
- **THEN** the read still uses the stored project ID and owning workspace ID

#### Scenario: The user differs from the implicit local human

- **WHEN** a server turn persists a user message for the current viewer and builds the enabled digest
- **THEN** the read uses that message's actual author ID for the user binding

### Requirement: Generation honors the captured backend and model binding

A turn SHALL use the backend and model binding in the configuration resolved at turn start by default. An override selecting a different backend SHALL use that backend's model selection and leave the agent identity intact. A concrete model that the selected backend cannot serve SHALL fail through the existing backend error path.

#### Scenario: Agent is edited between turns

- **WHEN** the agent's backend, model, or system prompt changes after a session is created and before a turn starts
- **THEN** the turn uses the current backend, model binding, and instructions

#### Scenario: A different backend is selected for one turn

- **WHEN** a turn specifies a different backend
- **THEN** the turn uses that backend's model selection while retaining the resolved instructions and agent identity

### Requirement: Tool calls are executed until a text reply is produced

In client tool mode, when a completion contains tool calls, the loop SHALL execute each call, append the assistant message and the resulting tool messages, and request another completion. A client-mode turn MUST make at most the resolved agent's `max_steps` backend calls, defaulting to 100, and each backend call and tool execution MUST appear in the event stream.

#### Scenario: Tool step

- **WHEN** the backend returns a completion containing a tool call
- **THEN** the stream reports the tool call and its result
- **AND** the loop requests another completion whose prompt includes the assistant and tool messages

#### Scenario: Turn finishes with a text reply

- **WHEN** the backend returns a completion with text and no tool calls
- **THEN** the turn finishes successfully

#### Scenario: Default maximum steps

- **WHEN** an agent has no explicitly configured maximum step count
- **THEN** its turn permits up to 100 backend calls

#### Scenario: Step limit exceeded

- **WHEN** the backend keeps returning tool calls and `max_steps` backend calls have been made
- **THEN** the turn ends with `TurnFailed` reason `max_steps_exceeded`

### Requirement: Turn failures are reported as events

The loop SHALL report a backend error, an unknown session, an exceeded step limit, a
session conflict and a storage error as `TurnFailed` with reasons `backend_error`,
`session_not_found`, `max_steps_exceeded`, `session_conflict` and `storage_error` respectively. A
`backend_error` caused by a backend error MUST also carry that error's kind. It MUST NOT raise for
these conditions, MUST retain messages already appended to the session, and MUST let task
cancellation propagate.

#### Scenario: Unknown session

- **WHEN** a turn is started for a session id the store does not know
- **THEN** the stream ends with `TurnFailed` reason `session_not_found`

#### Scenario: Backend failure keeps partial history

- **WHEN** the backend raises during a turn after the user message was appended
- **THEN** the stream ends with `TurnFailed` reason `backend_error`
- **AND** the session still contains the appended user message

#### Scenario: Backend failure carries its kind

- **WHEN** the backend fails with an error of kind `timeout`
- **THEN** the stream ends with `TurnFailed` reason `backend_error`
- **AND** its `error_kind` is `timeout`

#### Scenario: Tool failure

- **WHEN** a tool raises while executing a requested call
- **THEN** the loop records the diagnostic as a tool result and emits no `TurnFailed` for it
- **AND** the turn continues

#### Scenario: Cancellation propagates

- **WHEN** the task running a turn is cancelled
- **THEN** cancellation propagates instead of being converted into a failure event
- **AND** the backend stream is cancelled

#### Scenario: Closing the event iterator cancels generation

- **WHEN** the consumer closes the event iterator while the backend is still streaming
- **THEN** the backend stream is cancelled and its connection is released promptly
- **AND** partial assistant text is not appended to the session
- **AND** the user message already appended stays in the session

#### Scenario: Session conflict ends the turn

- **WHEN** two turns append to the same session with a stale expected count
- **THEN** the losing turn's stream ends with `TurnFailed` reason `session_conflict`
- **AND** the messages already appended remain in the session

#### Scenario: Storage error ends the turn

- **WHEN** the session store refuses to open or write the database
- **THEN** the stream ends with `TurnFailed` reason `storage_error`

### Requirement: Turns are read-only with respect to memory

A turn SHALL write to memory only through an explicit call to an enabled memory mutation tool. Automatic recall and normal turn completion SHALL remain read-only with respect to memory. A lifecycle save pass SHALL run separately from the ordinary turn and SHALL use the same explicit tool-write rule.

#### Scenario: Completed turn stores nothing

- **WHEN** a turn finishes successfully without invoking a memory mutation tool
- **THEN** the ordinary turn writes no memory record

#### Scenario: A tool writes memory

- **WHEN** a turn successfully invokes an enabled memory mutation tool
- **THEN** the change commits through the normal tool execution path
- **AND** a later failure or cancellation of the turn leaves the committed change intact

### Requirement: Turns expose only enabled and available memory tools

A turn SHALL capture its agent's memory permissions at start. In a tool-capable backend mode the harness SHALL advertise and allow invocation of tools granted by those permissions and supported by the configured memory service. Memory tools SHALL use the usual execution, step budgeting, error reporting, events, and tool authorship for that mode.

#### Scenario: The agent's tool selection changes

- **WHEN** an operator disables a memory tool during a running turn
- **THEN** the running turn retains its captured selection and the next turn excludes that tool from both advertisement and invocation

#### Scenario: The runtime cannot execute memory tools

- **WHEN** the backend has no tool support or the turn runs in the conformance or ephemeral CLI profile
- **THEN** memory tools are unavailable for the turn even if selected on the agent

#### Scenario: A single grant enables browsing
- **WHEN** a regular tool-capable turn with durable memory has only `memory_read`
- **THEN** its callable memory tools are exactly `memory_list`, `memory_search` and `memory_read` in client and native modes

#### Scenario: No explicit reading
- **WHEN** read is disabled but an automatic digest is enabled
- **THEN** none of the three read tools can be called and digest eligibility stays unchanged
- **AND** each selected mutation remains independently callable when supported

### Requirement: Time and identifiers are injected

A turn MUST obtain the current time and every new identifier only from injected clock and identifier
generator dependencies, whose defaults are UTC now and a random 32-character hex string. Two runs
with the same inputs and the same injected values MUST produce the same identifiers and event order.

#### Scenario: Deterministic run

- **WHEN** the same turn is run twice with a fixed clock and identifier generator
- **THEN** both runs produce the same message and session identifiers
- **AND** both runs produce the same event order

### Requirement: Domain objects are immutable and node-agnostic

The domain objects exchanged between components MUST be immutable, use opaque string identifiers, and
carry no node, host or placement concept. A turn MUST be able to run for any caller-supplied opaque
session identifier without additional host context.

#### Scenario: Opaque session identifier

- **WHEN** a turn runs for a session whose identifier is an arbitrary opaque string
- **THEN** the turn completes without requiring a node or host field

### Requirement: Messages support four roles

A message MUST carry one of the roles `system`, `user`, `assistant` or `tool`, and its content MUST be
preserved verbatim by the components that pass it through.

#### Scenario: Tool result message

- **WHEN** a tool call is executed
- **THEN** the resulting tool message has role `tool` and its content is the tool result text

### Requirement: Component interfaces are asynchronous where they perform I/O

The inference backend, session store, memory, tool and tool registry contracts MUST expose
asynchronous operations for anything that may perform I/O, and the loop MUST await them. Backends
that hold external resources SHALL expose `aclose()` to release them.

#### Scenario: Async execution

- **WHEN** the loop calls the backend, store, memory or a tool
- **THEN** the call is awaited rather than executed synchronously

#### Scenario: Backend close releases resources

- **WHEN** `aclose()` is called on a backend that holds external resources
- **THEN** those resources are released
- **AND** calling `aclose()` again is safe and has no effect

### Requirement: The inference backend streams completion chunks
An inference backend MUST expose an asynchronous stream of text and reasoning deltas, complete tool calls, and exactly one final chunk with finish reason, optional usage and actual model name. A shared helper SHALL collect the ordered content and metadata.

#### Scenario: Streamed completion
- **WHEN** a backend produces text for a prompt
- **THEN** the consumer receives one or more text-delta chunks in order
- **AND** the stream ends with exactly one final chunk

#### Scenario: Tool-call chunk
- **WHEN** the model requests a tool call
- **THEN** the stream carries a complete tool-call chunk with its name and arguments
- **AND** partial tool-call arguments are not streamed

#### Scenario: Collected completion
- **WHEN** a chunk stream is collected
- **THEN** the resulting completion contains the ordered text and reasoning parts, every tool call and the final finish reason
- **AND** it carries token usage and model name when reported

### Requirement: Completion requests carry optional sampling parameters

A completion request SHALL carry the prompt messages, the advertised tool specs, and the optional
sampling parameters `temperature` and `max_tokens`. A completion SHALL report its finish reason and
optional token usage.

#### Scenario: Sampling parameters passed through

- **WHEN** a request specifies a temperature and a maximum token count
- **THEN** the backend receives both values with the prompt

#### Scenario: Completion metadata

- **WHEN** a completion is produced
- **THEN** it carries a finish reason
- **AND** it carries token usage when the backend reported it

### Requirement: A turn emits text deltas before the aggregated response
Between `ModelRequested` and `ModelResponded`, a turn MUST emit a `ModelDelta` for each nonempty text or reasoning delta in order, identifying its part type. An empty delta that carries no other change MUST NOT produce a `ModelDelta`. A chunk carrying meaningful state such as token usage or other metadata MUST remain available in the turn's persisted diagnostic/accounting record even when it produces no content delta. `ModelResponded` MUST carry the fully aggregated assistant message.

#### Scenario: Delta ordering
- **WHEN** the backend streams several nonempty text or reasoning deltas during one step
- **THEN** the turn emits one `ModelDelta` per nonempty delta in the same order
- **AND** every `ModelDelta` appears after `ModelRequested` and before `ModelResponded`

#### Scenario: Empty reasoning chunk has no other change
- **WHEN** the backend produces an empty reasoning delta with no usage or other metadata change
- **THEN** the turn does not emit or persist a standalone `ModelDelta` for that chunk
- **AND** the chunk remains represented in the persisted backend diagnostic record

#### Scenario: Empty content chunk carries usage or metadata
- **WHEN** a backend response has no content text but carries token usage or other meaningful metadata
- **THEN** the turn emits no empty `ModelDelta`
- **AND** the usage or metadata is retained in the persisted response and accounting records

#### Scenario: Aggregated response
- **WHEN** the deltas for a step have been emitted
- **THEN** `ModelResponded` carries the ordered parts and all tool calls
- **AND** the terminal event is unchanged

### Requirement: Backend failures expose a machine-readable kind

A backend error MUST carry one of the kinds `unavailable`, `timeout`, `model_not_found`, `rejected`,
`server_error`, `bad_response`, `load_failed`, `context_length_exceeded`, `rate_limited`, `refused`
or `unsupported_language`, so callers can react without parsing message text.

#### Scenario: Error kind is available

- **WHEN** a backend operation fails
- **THEN** the raised backend error exposes one of the defined kinds
- **AND** its message remains human-readable

### Requirement: The loop passes the stored message count on every append
The loop remembers how many messages the session holds and passes it as the expected count on each
append, so concurrent writers cannot silently interleave messages in one conversation.

#### Scenario: Expected count matches on continue
- **WHEN** a turn continues a session whose message count has not changed since it was loaded
- **THEN** the append uses the stored count and succeeds

#### Scenario: Expected count mismatch ends the turn
- **WHEN** a turn continues a session that another writer has appended to in the meantime
- **THEN** the append raises `SessionConflict` and the turn ends with `TurnFailed` reason
  `session_conflict`

### Requirement: The loop can accept a caller-supplied user message
The loop SHALL accept a prepared user `Message`, including its identifier and content, together with a flag stating whether that message is already stored. When the flag is set the loop MUST NOT append the message again, MUST use the supplied identifier in its history and event accounting, and MUST begin from the stored message count. When the flag is unset the loop keeps creating and appending the message itself.

#### Scenario: Already persisted input is not duplicated
- **WHEN** a turn runs with a caller-supplied user message marked as already stored
- **THEN** the session contains exactly one copy of that message
- **AND** the message keeps the supplied identifier

#### Scenario: Loop still persists its own input
- **WHEN** a turn runs without a caller-supplied message
- **THEN** the loop creates the user message and appends it once

#### Scenario: Expected count accounts for the stored message
- **WHEN** the caller persisted the user message before starting the loop
- **THEN** the first assistant append uses the message count that includes it

### Requirement: The domain exposes a turn record and a turn store

The domain SHALL define a `Turn` record with an opaque id, session id, status, optional failure reason, error kind and detail, backend id, input message id, and start and finish timestamps. It SHALL define a turn store interface to create, finish, fetch, find the active turn for a session and mark orphaned running turns as failed. A turn with a durable user-input continuation SHALL remain active while waiting for an answer or for its accepted answer to be handed back to execution. Orphan reconciliation SHALL preserve those continuations. Turn identifiers and the interface MUST remain store-agnostic.

#### Scenario: Turn record carries its outcome

- **WHEN** a turn is fetched after finishing
- **THEN** it carries one terminal status, its timestamps and the input message id

#### Scenario: Active turn lookup

- **WHEN** a session has a running turn
- **THEN** the turn store returns that turn as the session's active turn

#### Scenario: Orphan reconciliation

- **WHEN** the store is asked to mark running turns as orphaned
- **THEN** every running turn without a durable user-input continuation becomes failed with the given reason
- **AND** a durably suspended turn remains active

#### Scenario: Waiting turn lookup

- **WHEN** a session is waiting for user input
- **THEN** active-turn lookup returns that same turn

### Requirement: The aggregated response event carries the stored assistant message
The event reporting a completed backend step SHALL carry the assistant `Message` that was persisted for that step, in addition to the aggregated completion, so a consumer can present the message with its stored identifier without re-reading the session.

#### Scenario: Responded event names the stored message
- **WHEN** a backend step completes and the assistant message is persisted
- **THEN** the response event carries that message with its stored identifier
- **AND** the event still carries the aggregated completion

#### Scenario: Failed append emits no response event
- **WHEN** the assistant message cannot be persisted
- **THEN** no response event is emitted for that step
- **AND** the turn ends with the storage or conflict failure reason

### Requirement: Turn failure reasons cover runner-level outcomes
The shared turn failure vocabulary SHALL include `event_limit_exceeded`, `server_shutdown` and `server_restarted` in addition to the loop's existing reasons, so a turn that fails outside the loop still carries a machine-readable reason.

#### Scenario: Runner-level reason is representable
- **WHEN** a turn is failed because its event volume exceeded the cap, the server shut down or the process restarted
- **THEN** the recorded failure reason is respectively `event_limit_exceeded`, `server_shutdown` or `server_restarted`

### Requirement: Messages enforce role-specific content
Messages SHALL be immutable role-tagged user, assistant, tool or prompt-only system values. User, tool and system messages accept text parts; assistants accept text and reasoning parts and tool calls. Tool messages require a tool call id. Invalid combinations MUST raise `ValueError`. System messages MUST NOT be stored in sessions or exposed by the API.

#### Scenario: Invalid reasoning in user input
- **WHEN** a user message is constructed with reasoning
- **THEN** construction raises `ValueError`

### Requirement: Reasoning is persisted but not replayed
Content SHALL retain ordered text and reasoning parts, merging adjacent deltas of the same type. The message text accessor SHALL join text only. Prompt construction and backend mappings MUST omit reasoning and unknown parts.

#### Scenario: Prompt after reasoning
- **WHEN** an assistant message with reasoning and text appears in history
- **THEN** a subsequent backend prompt contains its text but no reasoning

### Requirement: Assistant messages carry per-call generation metadata
Each completed model call SHALL attach generation metadata to its assistant message: backend id and optional actual model, open-string finish reason, token usage and elapsed milliseconds measured with the injected clock.

#### Scenario: Tool turn has multiple calls
- **WHEN** a turn invokes a tool and then calls the model again
- **THEN** each resulting assistant message has its own generation metadata

### Requirement: Backend capabilities govern tool execution

Backends SHALL declare tool mode `none`, `client`, or `native`, statefulness and whether they report
usage. The loop SHALL reject a request with advertised tools and mode `none` as backend error
`rejected` before generation. Native mode receives a loop-owned executor; client mode does not.

#### Scenario: Unsupported tools
- **WHEN** an agent advertises tools to a backend with tool mode `none`
- **THEN** the turn ends with backend error kind `rejected` before calling the backend

### Requirement: Conversation affinity is optional

Completion requests SHALL carry the opaque session id as an optional conversation id while retaining
the complete authoritative message list.

#### Scenario: Stateless backend
- **WHEN** a stateless backend receives a conversation id
- **THEN** it can ignore that id and process the complete messages

### Requirement: Native tool execution is visible and bounded

The loop SHALL execute native callbacks through its registry and emit and persist assistant tool
calls and tool results in chronological order, interleaved with streamed text. The initial backend
call consumes one step; each native tool call consumes one further step before execution. A call
without budget SHALL end the turn as `max_steps_exceeded`.

#### Scenario: Native tool call
- **WHEN** a native backend invokes a tool
- **THEN** the loop emits `ToolCalled` and `ToolReturned` and persists the corresponding assistant
  and tool messages before the final assistant message

#### Scenario: Budget exhausted
- **WHEN** a native tool call would exceed `max_steps`
- **THEN** the call is not executed and the turn ends with `max_steps_exceeded`

### Requirement: Extended backend error vocabulary

Backend errors SHALL additionally support `rate_limited`, `refused` and `unsupported_language`. They
SHALL end turns with `backend_error` and the corresponding error kind.

#### Scenario: Refusal
- **WHEN** a backend declines a request on safety grounds
- **THEN** the turn fails with `backend_error` and kind `refused`

### Requirement: Transcript messages identify their producers

Every user, assistant, and tool message SHALL carry an immutable author identity made up of a kind and an opaque id. Prompt-only system content remains outside the transcript. The loop SHALL preserve caller-provided user authorship and use the turn's agent identity for all assistant messages, including tool calls.

#### Scenario: Prepared user input

- **WHEN** the loop receives a prepared user message, including one already persisted by the caller
- **THEN** the message keeps the supplied human author in history

#### Scenario: Backend override

- **WHEN** a turn uses a different backend for one generation
- **THEN** its assistant messages still carry the turn's configured agent identity

### Requirement: Tool result authors come from the executing producer

Returned tool content SHALL use the author identity of the resolved tool producer. The tool identity SHALL incorporate its source. A subagent executing as a tool SHALL be identified as the producer in that tool context. Result-to-call linkage SHALL continue to use the call id.

#### Scenario: Same name across tool sources

- **WHEN** tools with the same name are executed from two distinct sources
- **THEN** their results have distinct tool author identities
- **AND** each result keeps the id of its originating call

#### Scenario: Agent invoked as a tool

- **WHEN** an agent invokes a subagent through a tool registration
- **THEN** the returned message identifies the subagent in its tool context
- **AND** the assistant message containing the call identifies the invoking agent

#### Scenario: Native callback diagnostic

- **WHEN** the native callback executor persists an error response that it generated
- **THEN** the diagnostic identifies the runtime producer
- **AND** the result retains the call id and existing native continuation behavior

### Requirement: Terminal outcomes preserve recorded authorship

A failed or cancelled turn SHALL retain the authors of its already-persisted messages.

#### Scenario: Turn cancelled after a message was stored

- **WHEN** a turn is cancelled after its input or other messages have been stored
- **THEN** each retained message keeps its original author

### Requirement: Failed client tool calls have recorded replies

When lookup or invocation of a client-mode tool fails, the loop SHALL persist a short
executor-authored diagnostic linked to the call id and continue the turn. The diagnostic SHALL
use the existing guarded append, and the failure SHALL retain its detail and executor-author
semantics. Every call in the stored assistant call list SHALL still be invoked and answered; only
an assignment disposition stops the remaining calls, and their replies are recorded together.

#### Scenario: A client tool fails in a batch

- **WHEN** a client-mode tool call fails after the assistant's call list was stored
- **THEN** the loop records the failure and still invokes and records a reply for each remaining call
- **AND** the turn proceeds to the next model step with every stored call answered

#### Scenario: An unknown tool is requested

- **WHEN** the tool registry cannot resolve a client-mode call
- **THEN** the loop records an executor diagnostic that explains the tool is unknown, unavailable
  or disallowed as applicable
- **AND** the turn continues

#### Scenario: A later client-mode turn uses the failed call's history

- **WHEN** a later turn projects history containing the failed tool call
- **THEN** its model input includes the stored explanation linked to that call

### Requirement: Tool failure replies explain the cause in plain language

An executor-generated tool failure reply SHALL start with `[tool error]` and include a brief
plain-language reason when the harness has a safe specific cause. The diagnostic SHALL be bounded
and single line. It MUST exclude secrets, raw exception and provider payloads, stack traces, and
raw tool argument values. When a safe specific cause is unavailable, it SHALL explain that an
internal error prevented the operation.

For an `exec` launch failure, the diagnostic MAY include the executable display name derived from
the parsed launch target. The name MUST be bounded, single line, and sanitized. The diagnostic
MUST omit the name when it cannot be safely displayed and exclude the executable directory, working
directory path, and remaining command arguments.

#### Scenario: An edit fails to find a unique match

- **WHEN** `edit` finds no occurrence of the requested old text or finds multiple occurrences
- **THEN** the reply distinguishes absence from ambiguity without repeating the old or replacement text

#### Scenario: Another tool receives an invalid argument

- **WHEN** a tool rejects a missing or invalid argument with a known reason
- **THEN** the reply identifies the required argument or valid form in words

#### Scenario: A malformed ask_user call reaches the resumable handler

- **WHEN** an eligible client-mode `ask_user` call fails validation
- **THEN** the reply explains the validation problem
- **AND** no pending user-input request is created
- **AND** the turn continues so the model can correct the call

#### Scenario: Unexpected exception contains sensitive data

- **WHEN** a tool raises an unexpected exception containing credentials or a raw payload
- **THEN** the tool reply gives an internal-error explanation without any of that text

#### Scenario: A native callback returns a failure

- **WHEN** invocation or lookup fails during a native tool callback
- **THEN** the active model invocation receives the same safe explanation stored in the linked
  reply, through the existing continuation path

#### Scenario: Exec reports an executable launch failure

- **WHEN** an `exec` diagnostic can safely identify the executable
- **THEN** the tool reply includes the executable display name and omits any directory and other arguments

### Requirement: Model events use transcript producer identity

The loop SHALL use the turn's agent identity for model requests, text and reasoning deltas, and
assistant messages, including in native mode. Each model response event SHALL expose the author of
its persisted assistant message.

#### Scenario: Generation uses a backend override

- **WHEN** a turn uses a backend override and streams text or reasoning
- **THEN** its model request, deltas, and stored assistant response all identify the same turn agent

### Requirement: Tool events identify both sides of execution

In client and native modes, the loop SHALL report the invoking agent and any resolved
source-qualified executing producer before invoking a tool. A tool return event SHALL expose the
author of the stored result. The loop SHALL preserve the existing distinction between tool output and
diagnostics produced by the native executor.

#### Scenario: Subagent output uses its registration identity

- **WHEN** an agent invokes a subagent through a tool registration
- **THEN** the call event identifies the invoking agent and the subagent in its tool context
- **AND** the return event and stored tool message identify that same executing producer

#### Scenario: Native executor synthesizes a diagnostic

- **WHEN** a native callback produces an executor-generated diagnostic after an invocation error
- **THEN** the call event identifies the resolved tool, when available
- **AND** the return event and stored diagnostic identify the native executor and retain the call id
- **AND** generation can continue using the diagnostic

### Requirement: Tool calls may expose a harness-resolved display label

A resolved tool MAY supply a synchronous display label for a call. When one is supplied, the loop
SHALL attach it to the call before persisting the assistant message and SHALL include the same
value in `tool.called` and `model.responded`. The label MUST NOT change the call arguments, the
model prompt, tool resolution, or execution. A failed label lookup MUST NOT fail the turn; the
call stays unlabeled.

#### Scenario: A load_skill call names its Skill

- **WHEN** the model calls `load_skill` with the ID of a Skill in the turn's effective Skill set
- **THEN** the emitted call and the persisted assistant message carry the Skill's name as the label
- **AND** the call arguments still contain the original Skill ID

#### Scenario: A tool supplies no label

- **WHEN** a resolved tool supplies no display label
- **THEN** the call is persisted and emitted without a label

#### Scenario: A call target cannot be resolved

- **WHEN** `load_skill` receives an ID outside the turn's effective Skill set
- **THEN** the call carries no label and the existing tool error is unchanged

#### Scenario: Label resolution fails

- **WHEN** a tool's display-label lookup raises an error
- **THEN** the turn continues with an unlabeled call

### Requirement: Terminal agent-loop failures name their source

Every newly reported terminal failure from the loop SHALL include the source defined by the HTTP
contract's failure reason table. The loop SHALL preserve existing failure reasons, error kinds, and
prior persisted messages.

#### Scenario: Backend fails during generation

- **WHEN** model generation fails with a backend error
- **THEN** the terminal failure carries `backend_error`, the existing backend error kind, and the
  same author identity as the model request

#### Scenario: A resolved client-mode tool fails

- **WHEN** a resolved client-mode tool raises during invocation
- **THEN** the loop records the diagnostic as a tool result and reports no terminal failure
- **AND** the historical `tool_error` source rule still describes turns recorded before recovery

#### Scenario: Client-mode registry cannot resolve the tool

- **WHEN** the model calls a name unknown to the client-mode registry
- **THEN** the loop records the registry diagnostic as a tool result and reports no terminal failure

#### Scenario: A turn exhausts its step budget

- **WHEN** a client-mode or native-mode turn exhausts its step budget
- **THEN** the terminal failure carries `max_steps_exceeded` with the turn agent as its source

#### Scenario: A session operation fails

- **WHEN** a session lookup, guarded append, or other storage operation fails
- **THEN** the terminal failure retains the corresponding reason and identifies the responsible store
  as its source

#### Scenario: Memory recall fails

- **WHEN** a memory recall exception ends the turn
- **THEN** the loop emits one terminal failure with the existing reason classification, including
  `storage_error` for ordinary recall exceptions, and identifies the configured memory
  implementation using the same author identity as a successful recall
- **AND** the user message remains in history, and the loop emits neither a successful recall
  nor a model request

### Requirement: Ordinary turns offer built-in memory guidance on demand

A regular CLI or server turn with at least one callable memory tool SHALL automatically include the resolved built-in `using-memory` Skill, when available, in the effective Skill set. A same-name Skill already effective through an attachment or integration SHALL take precedence. The catalog and on-demand loader SHALL use the same effective definition.

#### Scenario: Clean install and upgrade use the same rule

- **WHEN** a new agent or an agent reopened after upgrade runs a regular turn with selected memory tools and the bundled guide available
- **THEN** the model receives the built-in guide's name and situation-based description and can load its body through the existing loader
- **AND** the initial prompt omits the body

#### Scenario: A memory tool is selected but unavailable

- **WHEN** a turn has no callable memory tool, including conformance, ephemeral CLI, and backends without tool support
- **THEN** the turn does not contribute the guide automatically

#### Scenario: An operator changes the effective built-in roots

- **WHEN** the configured built-in roots contain no valid definition for the guide
- **THEN** the turn has no automatic guide and continues with its available tools

#### Scenario: A same-name Skill is already effective

- **WHEN** the turn already has an effective `using-memory` Skill
- **THEN** the catalog and loader retain that definition once, in its existing position


### Requirement: Detect consecutive repetition during streamed generation

The harness SHALL watch contiguous text or reasoning in each incremental model response. It SHALL detect adjacent exact copies of a fragment when its shortest repeating unit meets the configured minimum length and repeat count. Detection SHALL be independent of delta chunk boundaries and preserve case, whitespace, and Unicode code points.

#### Scenario: A reasoning fragment repeats across chunks
- **WHEN** a genuinely streaming response reaches the configured repeat count for an eligible fragment split across reasoning deltas
- **THEN** the harness detects the repetition before requesting more output
- **AND** rechunking the same reasoning text yields the same interruption point

#### Scenario: A short pattern cannot be grouped to qualify
- **WHEN** a long run consists of exact copies of a unit shorter than the configured minimum
- **THEN** grouping several copies together does not make the run eligible

#### Scenario: Boundaries end a repetition run
- **WHEN** copies are separated by different text, a switch between text and reasoning, a tool call, or a new completion or message
- **THEN** copies on opposite sides of that boundary do not count as one run

#### Scenario: Ordinary structured output completes
- **WHEN** a table, code sample, or list repeats its layout while varying its values and contains no eligible run of exact copies
- **THEN** the harness lets generation finish normally

#### Scenario: The backend returns a completed response
- **WHEN** an adapter exposes output only after generation has already completed, even if it wraps that output in delta chunks
- **THEN** the harness skips repetition detection

### Requirement: Repetition stops the active generation and preserves partial output

On detection, the harness SHALL stop consuming the active backend stream and request immediate termination through its cleanup path. It SHALL preserve the ordered answer and reasoning through the triggering character as an interrupted assistant message. It SHALL then end the turn once with reason `repetition_detected`, attributed to the turn agent, without starting another completion or invoking a queued tool call.

#### Scenario: Detection occurs before the end of a chunk
- **WHEN** a text delta contains the last character needed to confirm a repetition followed by more text
- **THEN** the published deltas and stored partial message end at that character
- **AND** final model or usage metadata unavailable at interruption is left unset

#### Scenario: Earlier tool work is already committed
- **WHEN** a repeat is detected after a tool call and result have already been committed
- **THEN** the earlier records are kept and the partial message follows them
- **AND** any tool request buffered for the interrupted segment and not already executed is discarded

#### Scenario: The user chooses how to proceed
- **WHEN** a repetition interrupts the response
- **THEN** no automatic retry or sampling change occurs
- **AND** the session can accept a subsequent user turn

### Requirement: The turn prompt advertises built-in documentation

When the packaged documentation source is available, the harness SHALL append a compact documentation catalog to the trusted system prompt after Skill summaries and before the digest. The catalog SHALL list each available audience and its chunk count and SHALL NOT include chunk text. It SHALL remain stable for the turn. When the source is unavailable, no catalog section is added.

#### Scenario: Documentation is available

- **WHEN** a turn starts with a loaded documentation artifact
- **THEN** the trusted system prompt includes each available audience and its chunk count
- **AND** the catalog appears after the Skill summaries and before the digest message

#### Scenario: Documentation is unavailable

- **WHEN** a turn starts without a loaded documentation artifact
- **THEN** the prompt contains no documentation catalog section
- **AND** the rest of the prompt composition is unchanged

#### Scenario: The catalog contains no chunk text

- **WHEN** the prompt includes the documentation catalog
- **THEN** the catalog contains metadata and counts only
- **AND** no documentation chunk body appears in the trusted system prompt

#### Scenario: The catalog is stable across model requests

- **WHEN** one turn makes multiple model requests after tool calls
- **THEN** each request uses the same documentation catalog
- **AND** the turn does not rebuild it from disk

### Requirement: The automatic digest excludes built-in documentation

The automatic digest SHALL read only stored memory. Built-in documentation SHALL NOT appear as recalled entries or consume the digest budget. Documentation SHALL remain available through explicit memory search and read. The recall event SHALL describe only stored memory.

#### Scenario: Documentation does not enter the digest

- **WHEN** a turn starts with both stored memory entries and a loaded documentation artifact
- **THEN** the digest system message contains only eligible stored entries

#### Scenario: The digest budget is unaffected

- **WHEN** the digest budget is computed with documentation available
- **THEN** documentation chunks do not reduce the space available to stored entries
- **AND** an empty stored result produces no digest message

#### Scenario: Explicit documentation search still works

- **WHEN** the agent calls `memory_search` with an audience during the turn
- **THEN** documentation is returned from the read-only source
- **AND** the digest and recall event remain unchanged

### Requirement: Each turn captures effective role settings
Each turn, including a resumed session, SHALL resolve current defaults, agent role, agent choices and active session role grants once before assembling tools and Skills. Runtime restrictions including backend support, server configuration, integration readiness and resource context SHALL still apply. A configured permission SHALL NOT enable a disabled runtime capability.

#### Scenario: Change a role mid-turn
- **WHEN** an operator removes an inherited permission during a running turn
- **THEN** that turn retains its captured configuration and the next turn in the same session uses the new one

#### Scenario: Use a project Skill from a global role
- **WHEN** the role references a qualified Skill in project A and a session runs in project B
- **THEN** that reference remains configured but cannot advertise or load A's Skill in B

#### Scenario: Server disables execution
- **WHEN** the agent explicitly enables execution while the server disables it
- **THEN** the saved selection stays on and execution tools remain unavailable

#### Scenario: Edit a session role during execution
- **WHEN** a session role gains an eligible integration and loses its only Skill grant during a turn
- **THEN** the turn keeps its captured tools and Skills through continuation
- **AND** the next turn uses the revised integration and Skill selections

#### Scenario: Share an integration
- **WHEN** two roles grant the same ready integration
- **THEN** its eligible tools are registered once using the same checks as an agent role

### Requirement: Explain session instruction precedence
For active session roles the assembled model prompt SHALL identify eligible Skills contributed by session roles and explicitly state that session-role instructions take precedence over conflicting agent-role instructions. This rule MUST NOT change system constraints or grant capabilities. No semantic conflict detection is required.

#### Scenario: Distinguish instruction sources
- **WHEN** an agent role contributes a writing guide and a session role contributes a review guide
- **THEN** the prompt identifies the review guide as a session contribution and tells the model to prefer its instructions in a conflict with the writing guide

#### Scenario: No active session roles
- **WHEN** all session references are unavailable or the list is empty
- **THEN** no session instruction or extra tool is introduced

### Requirement: One history view for model requests and accounting
Every model request built from session history SHALL use the acting agent's participant view as its sole source of conversation context. Any history-based token accounting SHALL use that same view. Provider-reported usage SHALL remain authoritative. Except for the loaded Skill projection, one-user, one-agent chats SHALL retain identical model input and prompt cache behavior for identical runtime inputs.

#### Scenario: A tool completes during a turn
- **WHEN** generation continues after a tool result or a resumed turn
- **THEN** the request includes the updated participant view with the agent's completed exchange exactly once
- **AND** the existing system and digest ordering is preserved

#### Scenario: Account for the visible request
- **WHEN** context size is calculated for a log with multiple incoming authors and private tool activity from another agent
- **THEN** the calculation includes rendered labels and excludes hidden activity
- **AND** any token usage returned by the provider passes through unchanged

#### Scenario: Preserve the cached prefix
- **WHEN** a one-user, one-agent chat with a digest, compacted history and linked tool results unaffected by Skill retention continues with identical settings and inputs
- **THEN** serialized prompt roles, text, call data, cache controls and conversation affinity match the previous request construction
- **AND** no membership metadata or new labels enter the prompt

#### Scenario: Measure the actual Skill context

- **WHEN** the model receives retained instructions and several historical calls to the same Skill
- **THEN** measured context includes the actual rendered instructions once and counts the rendered call and result markers
- **AND** accounting excludes inaccessible and other participants' Skill bodies and preserves authoritative provider usage

### Requirement: Accounting follows the acting context
The system SHALL attribute reported usage once per completed model step to the acting participant and keep the latest measured context size distinct from cumulative usage. Unreported counts SHALL remain unknown. History measurements SHALL use the same participant view as generation.

#### Scenario: Resume after a tool step
- **WHEN** a completed model step reports usage before a pause and a second step runs after recovery
- **THEN** each reported count contributes once and the latest context measurement reflects the resumed view

### Requirement: Prompt cache continuity
Reusable prompt state SHALL be isolated by session and participant while preserving backend validity rules. Turn and ownership metadata MUST NOT alter provider prompts or invalidate otherwise reusable prefixes.

#### Scenario: Consecutive turns
- **WHEN** two turns with distinct IDs use the same eligible prefix in an existing single-agent chat
- **THEN** provider input and cache eligibility match the equivalent execution before migration
### Requirement: Retain successfully loaded Skills per participant

For each model request the acting participant SHALL receive exactly one full body per distinct successfully loaded and currently eligible Skill in that session's visible history, including loads before compaction. The effective turn definition SHALL supply the body. Only a committed successful built-in load_skill result linked to its own call SHALL activate a Skill. Neither a mention, failed call, metadata entry nor a claimed tool result is sufficient.

#### Scenario: Continue a planning conversation

- **WHEN** an agent loads openspec-propose, pauses before producing Tasks and the user asks it to continue in another turn
- **THEN** the first continuation request contains the full planning-only guidance including its stop condition without another load_skill call
- **AND** no unrelated unloaded Skill body is included

#### Scenario: Repeat a load

- **WHEN** the same Skill is successfully loaded by name and ID in one or several turns alongside another loaded Skill
- **THEN** the request contains each distinct Skill body once and each visible tool call keeps its corresponding result
- **AND** stored messages retain their original content and attribution

#### Scenario: Invalid activation

- **WHEN** an invocation fails, is incomplete, comes from another producer or appears only as text
- **THEN** it does not activate a Skill, even if a matching definition becomes available later

#### Scenario: Resume and restart

- **WHEN** execution continues after approval, tool recovery, provider retry or process restart
- **THEN** committed loads remain effective exactly once without rerunning tools, inventing transcript messages or changing unrelated historical placeholders

### Requirement: Respect effective Skill identity and participant boundaries

Loaded state SHALL be scoped to the acting session membership and resolved definition identity. The harness SHALL recheck eligibility at each turn using ordinary project, role and agent rules. It SHALL retain no stale body or substitute a different same-name Skill. Retention SHALL grant no additional privileges and preserve existing instruction precedence.

#### Scenario: Edit or revoke between turns

- **WHEN** a loaded definition changes during a turn
- **THEN** that turn retains its resolved version and the next eligible turn contains the updated version only
- **AND** removal, explicit exclusion or loss of visibility omits the body while leaving the transcript intact

#### Scenario: Same name in a new scope

- **WHEN** a different same-name definition becomes the winner after a move or configuration change
- **THEN** neither the old body nor the replacement body is restored by name and the replacement requires its own successful load

#### Scenario: Group and branch isolation

- **WHEN** participant A loads a Skill while participant B shares its agent configuration
- **THEN** B receives no body or private call marker from A and an unrelated session inherits nothing
- **AND** a branch can use only its corresponding participant's eligible loads within the inherited boundary plus its own local loads

#### Scenario: Older transcript

- **WHEN** a historical call lacks trustworthy proof of its resolved identity or participant
- **THEN** it retains ordinary omission behavior until a successful new load and no stale body is copied into the prompt
