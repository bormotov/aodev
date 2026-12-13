# Spec Delta

## ADDED Requirements

### Requirement: Persistent inline backend errors
On servers advertising `session-backend-errors`, chat SHALL load all failure pages on session open and refresh them after terminal reconciliation. Each failure SHALL remain visible as a distinct error with reason and safe detail outside collapsed activity, after its anchored message and before later messages. Chat MUST reconcile live and recovered failures by turn ID.

#### Scenario: Restart after a retry
- **WHEN** two turns fail with identical details, a retry succeeds and both server and browser restart
- **THEN** each failed turn has one inline error in its original position and the successful reply remains visible

#### Scenario: Stream and history overlap
- **WHEN** the same failure arrives through a live event, a turn lookup and a history refresh
- **THEN** the error is visible immediately and appears only once after reconciliation

#### Scenario: Missing anchor
- **WHEN** a historical failure has no known position after messages finish loading
- **THEN** chat shows it once with its timestamp and marks its position unknown

#### Scenario: History request fails
- **WHEN** the failure list cannot load
- **THEN** messages and the current live failure remain visible with a retry option for the failed read

#### Scenario: Older server
- **WHEN** the capability is absent
- **THEN** chat retains live failure display and makes no backend error history request
