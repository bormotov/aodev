# Spec Delta

## ADDED Requirements

### Requirement: Independent Debate ideas
Before round one each membership SHALL independently receive the launch brief and optional reference without peer output. Each accepted nonblank idea SHALL create an open run-local card with stable ID, original text and author membership. No valid initial ideas SHALL mean failure without publication.

#### Scenario: Identical independent ideas
- **WHEN** two memberships independently propose the same text
- **THEN** each gets its own attributed card and neither sees the other's submission before collection ends

### Requirement: Debate round order and ownership
Each round SHALL settle each phase before the next. All participants SHALL critique only other members' active cards against the same starting snapshot. Each objection SHALL identify a card, critic, round, nonblank argument and nonblank resolution criterion.

#### Scenario: Independent critique
- **WHEN** two peers critique one card
- **THEN** neither sees the other's new objections until the critique phase ends

### Requirement: Replies and verdicts
Only the author SHALL answer new and outstanding objections, defending or revising with attributed replies or withdrawing with a nonblank reason. Only the original critic SHALL judge each answered objection against its criterion as resolved or still disputed with a reason. Finally every member SHALL see the discussion and may submit new ideas, eligible for critique next round. Empty critique and new idea lists SHALL be valid.

#### Scenario: Revision with two critics
- **WHEN** the author revises and answers both critics and only one accepts the answer
- **THEN** the card is disputed and the other objection carries forward with its criterion and reply
- **AND** resolving that objection later leaves the card revised with original and current text available

#### Scenario: Invalid output
- **WHEN** a submission lacks a criterion, targets an unknown card or decides another critic's objection
- **THEN** the server rejects that submission, discloses the failure and leaves prior valid state intact

#### Scenario: Withdrawal
- **WHEN** an author withdraws during reply
- **THEN** the reason and prior exchanges remain visible and the card receives no more verdicts or critiques

### Requirement: Debate state and failure handling
Withdrawn cards SHALL remain withdrawn. Other cards with any outstanding objection SHALL be disputed, otherwise revised after a text change and open otherwise. Failed or malformed submissions SHALL contribute nothing and be disclosed. Missing replies or verdicts SHALL leave objections unresolved. A nonempty scheduled phase with no valid submissions SHALL fail the run without a result.

#### Scenario: Missing one verdict
- **WHEN** one critic times out and another returns a valid verdict
- **THEN** the first critic's objection stays open and the second verdict applies

#### Scenario: All critics fail
- **WHEN** every scheduled critique fails
- **THEN** the run fails without claiming agreement

### Requirement: Human pause between Debate rounds
HTTP session and chat SHALL expose round, limit, phase, progress, failures, cards, exchanges and committed user input across reloads. After each nonfinal round the run SHALL wait indefinitely for an authorized human to continue. During that pause the user SHALL be able to withdraw active cards with reasons, append constraints and ask questions. Continue SHALL commit the edits together and start exactly one next round.

#### Scenario: Continue without edits
- **WHEN** a user continues a paused round with empty edits
- **THEN** exactly one next round starts

### Requirement: Debate intervention effects
Constraints SHALL apply to all remaining rounds and questions SHALL be presented for response in the next round with answers visible in the discussion.

#### Scenario: Continue from another tab
- **WHEN** the user closes one idea, adds a budget and asks about cost before continuing
- **THEN** the next round excludes that idea, identifies the user and reason, and gives all members the budget and question
- **AND** replaying the same request starts no extra work and conflicting edits to that pause return 409

#### Scenario: Protected intervention
- **WHEN** an agent attempts continuation or a human submits a blank closure reason
- **THEN** the request fails without applying any edits or advancing the round

#### Scenario: Interrupt a pause
- **WHEN** Stop or server restart intervenes while paused
- **THEN** the chat is released without publication or redispatch and a late continuation fails

### Requirement: Debate completion
At round end the server SHALL publish immediately at the limit or when no new argument or idea was accepted, otherwise pause. Initial seeds SHALL be excluded from round additions. Count distinct explicit arguments in critiques, replies, question answers and verdicts per card (per question for answers), and new idea texts across the run, comparing trimmed text case-sensitively against prior and same-round entries. A status change, repeated reasoning or edit alone MUST NOT count.

#### Scenario: Repeated reasoning
- **WHEN** the round repeats earlier arguments with surrounding whitespace and adds no fresh idea
- **THEN** publication occurs without another pause even with an unresolved dispute

### Requirement: Debate result
The immutable result SHALL show the stop reason, all surviving cards with latest text, withdrawn cards with actor and reason, open disputes linked to surviving cards, attributed history, user input and failures. It SHALL distinguish unexamined final additions and preserve the source Board card.

#### Scenario: Last round addition
- **WHEN** a new idea arrives in the final round
- **THEN** it appears as an unexamined survivor and no further round starts

#### Scenario: No surviving ideas
- **WHEN** all ideas are withdrawn and the next completed round adds nothing
- **THEN** the result lists the withdrawals with reasons and empty survivor and dispute lists
