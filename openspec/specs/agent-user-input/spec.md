# agent-user-input Specification

## Purpose

Lets an interactive agent pause a turn for structured user input and continue after the user answers, including across a harness restart.

## Requirements

### Requirement: The harness accepts structured questions

The `ask_user` tool SHALL accept an ordered, nonempty list of questions. Each question SHALL have nonblank text, an explicit single- or multiple-choice mode, and an ordered list of one or more options with nonblank short labels and optional descriptions. The harness SHALL give questions and options stable identifiers for the lifetime of the request and provide a free-text answer path for each question.

#### Scenario: One call asks several questions

- **WHEN** a call asks a single-choice question and a multiple-choice question
- **THEN** the harness exposes one request with both questions in the supplied order
- **AND** the harness offers free-text input for each question independently of the supplied options

#### Scenario: Invalid question payload

- **WHEN** a call supplies an invalid question or option
- **THEN** the harness reports a tool error without creating a pending request

### Requirement: The harness validates answers as one submission

A submission SHALL answer every question exactly once and identify its pending request. Each answer SHALL contain one nonblank free-text response or distinct option identifiers from that question. A selected-option answer SHALL include exactly one option in single-choice mode and one or more in multiple-choice mode. Only the user bound to the interaction through the harness SHALL be eligible to answer.

#### Scenario: Mixed answers in one response

- **WHEN** the intended user selects several valid options for a multiple-choice question and enters free text for a single-choice question
- **THEN** the harness records both answers and resumes the turn

#### Scenario: Invalid submission leaves the request open

- **WHEN** a submission is incomplete, mixes text and selections for one question, includes a foreign or repeated option, exceeds the selection cardinality, or comes from another user
- **THEN** the harness rejects it without recording a partial answer or resuming the turn

#### Scenario: Duplicate or stale submission

- **WHEN** a submission is retried or arrives after the request was answered or cancelled
- **THEN** it cannot add another result, change the accepted answer, or trigger another resumption

### Requirement: Only resumable interactive turns can ask

The harness SHALL require an explicitly interactive turn, a human input adapter, and a tool execution path that can resume from durable state before advertising or executing `ask_user`. A call outside those conditions SHALL return or fail immediately without waiting.

#### Scenario: No user to answer

- **WHEN** a subagent, background run, memory-save pass, or turn without an eligible input adapter tries to invoke the tool
- **THEN** it receives an immediate unavailable outcome and creates no pending request

### Requirement: Waiting for input is durable and visible to the harness

The harness SHALL expose the session's waiting-for-user state and pending request only after persistence. A wait SHALL survive elapsed time and, in single-agent chats, process restart until a valid answer, dismissal or explicit cancellation. The turn SHALL perform no model or tool work while waiting.

#### Scenario: Restart while awaiting an answer

- **WHEN** the harness restarts in a single-agent chat after exposing a pending request
- **THEN** the same request is available for the same active session and turn
- **AND** a valid answer resumes that turn without replaying completed work or duplicating the initial user message

#### Scenario: Cancel a waiting turn

- **WHEN** the waiting turn is explicitly cancelled
- **THEN** the turn releases its place for the next eligible turn, the request can no longer be answered, and the already recorded question stays in history

#### Scenario: Restart during group input
- **WHEN** the server restarts while a group turn awaits input or has an accepted answer awaiting resumption
- **THEN** the turn MUST close, any pending request becomes unanswerable and no continuation runs
- **AND** committed answers remain in history and the user can submit a new message

### Requirement: The answer is recorded as the original tool result

The harness SHALL retain the question in the assistant tool call and store the accepted answers as a result linked to that call before resuming. The model SHALL receive the accepted answers through the ordinary tool-result path using the original turn's remaining step budget.

#### Scenario: Read history after a resumed turn

- **WHEN** a session is read after the turn has resumed
- **THEN** history contains the original question and exactly one accepted answer result linked to the original call

### Requirement: Requests carry untrusted display text and no authority

The harness SHALL treat agent-provided question text, option labels, and descriptions as literal untrusted display data. The request and answer SHALL represent information only and SHALL grant no permission or approval.

#### Scenario: Question includes markup or asks for approval

- **WHEN** a question includes markup, client commands, or text claiming an answer grants permission
- **THEN** the harness supplies the text as inert display data
- **AND** accepting the answer changes no authority or approval state

### Requirement: The intended user can decline a request

The intended user SHALL be able to dismiss the entire pending request. The harness SHALL store an explicit declined outcome as the linked tool result before continuing the original turn with its remaining step budget.

#### Scenario: The user dismisses a request

- **WHEN** the intended user dismisses a pending request
- **THEN** the model receives one tool result indicating the user declined to answer
- **AND** the original turn resumes without a new user message or a new turn

### Requirement: The tool description states the decision policy

The advertised `ask_user` description SHALL direct the model to ask before continuing when missing information or uncertainty could materially affect scope, externally observable behavior, compatibility, or acceptance criteria. It SHALL state that waiting for the user is a normal part of the workflow, forbid material decisions or guesses on the user's behalf, and permit reasonable assumptions for minor details when recorded.

#### Scenario: Material uncertainty arises

- **WHEN** the model lacks information that could materially change scope, externally observable behavior, compatibility, or acceptance criteria
- **THEN** the advertised description directs it to ask before continuing
- **AND** it presents the resulting wait as an expected part of the workflow rather than an error

#### Scenario: Only a minor detail is unresolved

- **WHEN** the missing detail cannot materially change the result
- **THEN** the description permits a reasonable assumption
- **AND** it requires that assumption to be recorded
- **AND** it still forbids making a material decision on the user's behalf

### Requirement: The tool description retains call mechanics

The advertised `ask_user` description SHALL retain the call mechanics: each question is single- or multiple-choice with short option labels, and the user may also answer any question in free text.

#### Scenario: The model inspects the tool before calling

- **WHEN** the model reads the advertised description
- **THEN** it learns the choice modes, the short-label option form, and the free-text answer path
- **AND** the JSON parameter schema remains the authority for argument structure
