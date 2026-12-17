# Spec Delta

## MODIFIED Requirements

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
