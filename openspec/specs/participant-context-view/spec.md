# participant-context-view Specification

## Purpose

Give each acting agent a consistent model-facing reading of a shared conversation while keeping other agents' private work out of its input.

## Requirements

### Requirement: Participant perspective
The view SHALL preserve the acting participant's assistant text and linked tool calls and results as its own turns. It SHALL render other participants' visible messages as incoming user input in conversation order. It MUST omit reasoning for all participants and exclude other agents' calls, arguments, results and private-only turns. Reading the log SHALL leave it unchanged.

#### Scenario: Two agents read one log
- **GIVEN** a user message and contributions from A and B, each with reasoning, a tool call alongside visible text, a linked result and a final reply
- **WHEN** A, then B, then A read that log
- **THEN** each sees its own assistant turns and tool exchange and only the other's visible text as incoming input
- **AND** neither sees reasoning, both readings for A are identical and the original log retains all content and attribution

#### Scenario: Another agent only uses tools
- **WHEN** B contributes only a call and result between the user's message and A's reply
- **THEN** A sees no extra message or placeholder for B

### Requirement: Incoming author labels
When more than one distinct other participant contributes visible input to the viewed history, the view SHALL label every such contribution with its author. With one or zero such authors it SHALL add no labels. System, automated and cross-session content SHALL retain its existing representation and SHALL NOT count as local speakers.

#### Scenario: A second speaker appears
- **WHEN** a user speaks twice and B replies while A is the reader
- **THEN** both user contributions identify the user and B's reply identifies B even if adjacent inputs share one provider message

#### Scenario: A delegated outcome arrives
- **WHEN** a user message is accompanied by system content and a cross-session outcome
- **THEN** the user text remains unlabelled and the system content and outcome keep their existing roles and text

### Requirement: Valid model history
The resulting request SHALL satisfy provider role ordering and preserve complete tool exchanges. Every replayed call SHALL have exactly one corresponding result with the same call ID and no unrelated input interrupting the batch. The view MUST NOT invent tool output or emit orphan results.

#### Scenario: Input arrives during a batch
- **WHEN** B speaks between A's two-call request and its linked results
- **THEN** A's request keeps both results with the calls and includes B's input after the batch
- **AND** B sees no part of A's tool exchange except any visible assistant text

#### Scenario: Incomplete history
- **WHEN** historical calls lack results or results lack matching calls
- **THEN** unmatched tool records are absent from replay and any visible text is preserved

### Requirement: Independent answers to one message
For every inference, continuation, summary and history estimate serving a selected turn, the view MUST exclude peer contributions to the same user message before labeling or counting speakers. It SHALL retain the acting participant's own current exchange. From the next ordinary user message onward, previous visible contributions SHALL follow normal perspective rules even for participants previously unselected.

#### Scenario: Second participant calls a tool
- **WHEN** A has answered and B calls a tool and resumes after approval on the same question
- **THEN** neither B's initial request nor its continuation or compacted context reveals A's answer or an author label caused by it
- **AND** B sees its own complete tool exchange and the user can read A's committed answer

#### Scenario: Next question
- **WHEN** B and previously unselected C answer the next message
- **THEN** both can see A's previous visible reply, C also sees B's previous visible reply and neither receives another participant's private records

### Requirement: Show the audience of group messages
Eligible group views SHALL identify effective recipients by name alongside each ordinary user request, including selections made without mentions. Visible agent replies SHALL identify their audience as the user and distinguish peer speakers from the user even when only a peer remains in view. Recipient annotations are independent of conditional author labels. Preserve attribution through continuations, summaries and estimates without changing the shared text.

#### Scenario: Earlier task for a peer
- **WHEN** A alone was selected for "edit this" and B later receives "review this"
- **THEN** B sees the first request addressed to A, A's visible reply to the user and the second request addressed to B

#### Scenario: Independent answers
- **WHEN** A has answered @all and B continues the same input after approval
- **THEN** B sees all addressed names but no answer from A to that input or private peer content

#### Scenario: Incomplete historical information
- **WHEN** an old input lacks reliable recipient records
- **THEN** its audience is shown as unknown without inferring it from the current selection or old text
