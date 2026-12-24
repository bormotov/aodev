# Spec Delta

## ADDED Requirements

### Requirement: Compatible ownership migration
Upgrade SHALL transactionally assign existing agent context values to the session's agent membership under the verified backup policy. It MUST preserve existing turns, continuations, attribution, message IDs, ordering and interruption metadata without synthesizing runs or inferring missing links.

#### Scenario: Mixed legacy history
- **WHEN** a compacted chat containing recorded HTTP turns and unlinked CLI history is upgraded and reopened twice
- **THEN** the agent owns the original checkpoint, existing turns remain readable and unlinked messages still participate in generation without new turn IDs

### Requirement: Store parity for execution state
Session stores SHALL retain participant state according to its lifetime, execution snapshots and optional message links. Admission SHALL commit a new input and its turn together where input is appended. Stored execution metadata SHALL survive terminal updates.

#### Scenario: Competing admissions
- **WHEN** two writers submit input to the same idle session concurrently
- **THEN** exactly one input and its corresponding turn commit and the losing attempt leaves no message

#### Scenario: Reopen after interruption
- **WHEN** a repetition failure commits with its partial message and the store reopens
- **THEN** the turn retains its snapshot and both the message link and interruption reference identify that failed turn
