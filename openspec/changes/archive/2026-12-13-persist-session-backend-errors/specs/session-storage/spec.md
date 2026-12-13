# Spec Delta

## ADDED Requirements

### Requirement: Durable backend failure placement
The store SHALL atomically associate every newly committed failed turn with reason `backend_error` with its position after the last visible message at failure time. It MUST enumerate one entry per such turn in stable completion order, independently of stream retention. History entries SHALL remain outside message counts, model input, compaction and memory saves.

#### Scenario: Failure after a tool result
- **WHEN** a backend fails after a visible tool result and a later turn succeeds
- **THEN** reopening the store places the failure after that result and before the later input, with no synthetic message

#### Scenario: Failed commit
- **WHEN** the terminal transition rolls back or loses a race to cancellation
- **THEN** no backend failure entry appears

#### Scenario: Upgrade existing sessions
- **WHEN** an older failed backend turn lacks recorded placement
- **THEN** its owning session exposes it once using the visible input as fallback or unknown placement if unavailable, preserving all original messages

#### Scenario: Branch boundary
- **WHEN** a branch inherits a prefix containing a newly recorded failure and the parent later fails again
- **THEN** only the first failure is inherited, subject to the same access checks as the prefix

#### Scenario: Session removal
- **WHEN** session deletion succeeds
- **THEN** its owned failure records are removed with its turns
