# scenario-runs Specification

## Purpose

Help a project compare independently proposed options and carry a ranked, attributable result into later work.

## Requirements

### Requirement: Fixed Ideas phases
The server SHALL define each phase's actors, visible input, output format and exit condition. Ideas SHALL advance through proposal, grouping, scoring and publication in order. Each phase SHALL wait for all its scheduled work to terminate. The chat and HTTP session SHALL expose current phase, completed and total steps, failure counts and terminal outcome across reloads.

#### Scenario: A proposal fails
- **WHEN** one of three participants fails and another finishes while the last is working
- **THEN** progress shows two of three settled with one failure and grouping waits for the last participant

### Requirement: Independent proposals
Each membership SHALL receive the launch brief and optional attachment independently and return up to the confirmed limit of nonblank option texts. Peers' responses SHALL remain private. A failed, malformed or over-limit response SHALL contribute nothing and leave other participants eligible. With zero valid options the run SHALL end failed without a document.

#### Scenario: Only one proposer succeeds
- **WHEN** A supplies two ideas and B exceeds the limit
- **THEN** only A's ideas advance and B remains eligible to score them

#### Scenario: No proposals
- **WHEN** every proposal response fails or is empty
- **THEN** the chat explains that no options were collected and scoring never starts

### Requirement: Anonymous grouping
A model SHALL receive anonymous references and proposal texts and group equivalent proposals. Code SHALL require a partition covering every original exactly once with no unknown references or empty groups. On failure it SHALL retain separate options and disclose the fallback. Each option SHALL preserve all original texts and the union of author membership IDs privately until publication.

#### Scenario: Overlap
- **WHEN** the model places one original in two groups
- **THEN** each original becomes a separate option without loss or duplication

#### Scenario: Shared suggestion
- **WHEN** A and B propose equivalent ideas grouped together
- **THEN** one option represents both originals and excludes both A and B from its electorate

### Requirement: Blind scoring
Each membership SHALL see only eligible anonymous options, the brief and optional attachment in a fresh scoring context. It SHALL receive no author mapping, previous responses or ballots. A ballot MUST give one integer from 1 through 5 per eligible option and may include one objection per score. Code SHALL reject the whole ballot on missing, extra, repeated or invalid votes and continue. Members with no eligible options SHALL skip scoring.

#### Scenario: Attempted self-vote
- **WHEN** a coauthor includes a score for their own option alongside valid scores
- **THEN** none of that ballot counts and other ballots remain valid

#### Scenario: Independent ballots
- **WHEN** C scores an option after D has voted
- **THEN** C sees the option text and opaque identifier without D's vote or the proposers' identities

### Requirement: Reproducible results
Code SHALL rank scored options by descending unrounded arithmetic mean, give equal means the same competition rank and order ties by stable option ID. The document SHALL show originals, authors, valid vote count, mean, minimum, maximum and objections from the lowest scores with nonblank objections per option. It SHALL disclose failures and list unscored options separately without invented values.

#### Scenario: Tie and dissent
- **WHEN** X receives 1 and 5 with objections, Y receives 3 and Z receives 2
- **THEN** X and Y share first place, Z is third and X shows range 1–5 and the objection accompanying 1

#### Scenario: No eligible voters or valid ballots
- **WHEN** every option has only coauthors or all eligible ballots fail
- **THEN** the completed document shows the options and authors as unscored with the reason and no winner

### Requirement: Stop and publication
Chat Stop SHALL idempotently cancel all work for the initiating message, including future phases. Restart SHALL interrupt unfinished scenarios without redispatch. Only successful publication SHALL atomically complete the run and save one immutable document visible in chat and retrievable from run history. Terminal runs SHALL release the chat for ordinary input.

#### Scenario: Stop wins the race
- **WHEN** the user stops during scoring and a late result arrives
- **THEN** the run stays cancelled, no document appears and repeating Stop cannot affect a later message

#### Scenario: Reopen after restart
- **WHEN** the server restarts with one completed and one active run
- **THEN** the completed document remains available and the interrupted run has no attachable result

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
