## ADDED Requirements

### Requirement: Verify task result history over HTTP

The HTTP-only suite SHALL select workflow versions by advertised capabilities in existing board, link, edit and scenario tests. It SHALL validate request failures, worker and history representations, concurrency, replay and context through a deterministic fixture. Existing v1 checks SHALL still execute against legacy implementations.

#### Scenario: Parallel execution and outcomes

- **WHEN** the suite starts a manual worker and a group run on one card
- **THEN** it verifies two workers, intermediate In progress after one result, and final Done only for a last completed outcome
- **AND** it exercises failed and cancelled final outcomes with zero workers and In progress, including an earlier successful result

#### Scenario: Repeat after Done

- **WHEN** a completed card is started again through each available entry point
- **THEN** the suite verifies preserved history, one worker per accepted request, unchanged literal first message and chronological earlier summaries in the new work context
- **AND** a result committed after admission is absent from that fixed snapshot

#### Scenario: Target selection and race

- **WHEN** concurrent Finish calls select the same worker and the winner retries its request
- **THEN** the suite verifies one committed result, identical replay, a conflicting second decision and unchanged unrelated workers
- **AND** malformed summaries, foreign references and retired routes produce the documented Problems without mutation

#### Scenario: Scenario documents

- **WHEN** each supported Ideas, Review or Debate fixture succeeds, stops or fails
- **THEN** successful task and launch reads reference the same document, unsuccessful ones expose only a textual task outcome, and all terminal workers disappear once
- **AND** a paused scenario and a normal chat reply retain their workers
