## ADDED Requirements

### Requirement: Review comments
Each round SHALL collect comments from every non-holder on the same current draft before revision. Each valid comment SHALL have a stable ID, author membership, round, nonblank text and classification as blocking or suggestion. The server SHALL preserve open blockers across rounds and disclose failed submissions. A round with no valid reviewer submissions SHALL fail without a result.

#### Scenario: Empty review
- **WHEN** all reviewers return valid empty lists and no blockers remain
- **THEN** the current draft is published unchanged

#### Scenario: Invalid classification
- **WHEN** one reviewer supplies an unknown classification and another submits a valid blocker
- **THEN** the first submission is discarded and reported and the valid blocker proceeds to revision

### Requirement: One accountable draft holder
Only the holder SHALL revise the draft. For a nonempty batch the holder SHALL provide a nonblank draft and exactly one nonblank answer to each new comment and each carried blocker. A reasoned answer may leave the text unchanged. Missing, duplicate or extraneous answers, an invalid draft or holder failure SHALL fail the run without publishing a partial revision.

#### Scenario: Suggestions only
- **WHEN** the holder incorporates one suggestion and explains why another was declined
- **THEN** the result retains both answers and neither suggestion requires closure or another round

#### Scenario: Missing reply
- **WHEN** the holder answers a blocker but omits a suggestion
- **THEN** the run fails without a result

### Requirement: Blocker decisions
After revision only the author membership SHALL be eligible to resolve its own open blockers as an agent. Each author SHALL see the revision and corresponding answers and may close or retain each blocker. A failed or invalid decision batch SHALL leave outstanding blockers open and be disclosed. The holder and other reviewers MUST NOT resolve them.

#### Scenario: Wrong membership
- **WHEN** a reviewer attempts to close a blocker authored by a different membership of the same agent
- **THEN** the decision is rejected and the blocker remains open

#### Scenario: Confirmed fix
- **WHEN** the author closes a blocker after checking the revised text
- **THEN** it is recorded as resolved and excluded from accepted risks

### Requirement: User closure accepts risk
An authorized human user SHALL be able to close an open blocker during an active Review through HTTP and chat. The UI SHALL explain that this single action accepts the risk. The first committed closure SHALL determine attribution and outcome. Repeating a successful user closure SHALL have no further effect. Conflicting closures and new changes after termination SHALL be rejected.

#### Scenario: Concurrent decisions
- **WHEN** the user closes a blocker while its author is checking the revision and the author later requests resolution
- **THEN** the result records exactly one accepted risk with the user decision preserved

#### Scenario: Closure before reply
- **WHEN** the user closes a newly filed blocker before the holder answers
- **THEN** the holder still answers it and the author need not decide it

#### Scenario: Unauthorized action
- **WHEN** an agent calls the human closure operation or a user targets a foreign project
- **THEN** the request fails without disclosing the thread or changing any decision

### Requirement: Automatic Review completion
The server SHALL finish required answers and author checks before evaluating each round. It SHALL automatically start the next round only if blockers remain and the limit permits. Otherwise it SHALL publish one immutable result containing the latest draft, attributed threads and answers, failures, outstanding blockers as open disagreements and user-closed blockers as accepted risks.

#### Scenario: Further revision
- **WHEN** a blocker remains after round one of three
- **THEN** round two starts on the revision without human confirmation and retains the blocker ID and previous answer

#### Scenario: Last round
- **WHEN** one blocker remains open and another was closed by the user at the limit
- **THEN** the final draft is published with one disagreement and one accepted risk and no further round starts

### Requirement: Review progress and interruption
The HTTP session and chat SHALL show round, limit, phase, settled and total steps, failures, current draft, validated threads and status across reloads. Stop SHALL be available throughout active Review. Stop or server restart before publication SHALL prevent further rounds and results and release the chat. Completed results SHALL remain accessible from history.

#### Scenario: Stop during revision
- **WHEN** the user stops during revision and a late replacement draft arrives
- **THEN** the run remains cancelled, no document is published and ordinary chat is available
