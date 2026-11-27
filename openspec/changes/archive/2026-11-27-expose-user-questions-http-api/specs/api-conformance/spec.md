# API Conformance Spec Delta

## ADDED Requirements

### Requirement: Covered behaviour - structured user input

The black-box suite SHALL gate structured input tests on `user-input`. A conformance server advertising it SHALL make `/ask-user` on the conformance backend produce a deterministic request with single- and multiple-choice questions and finish the same turn after answer or dismissal.

#### Scenario: Discover, answer and resume via HTTP

- **WHEN** the suite starts a deterministic input turn and disconnects or reconnects
- **THEN** it validates the request and resolution event schemas, the waiting state, the pending list and stable identifiers
- **AND** it verifies answer validation, busy protection, successful resolution and exactly one linked result on the original turn

#### Scenario: Dismissal, stale requests and cancellation

- **WHEN** the suite dismisses, retries a resolved request, targets an unknown request or cancels a waiting turn
- **THEN** it verifies the documented outcome, problem codes and absence of duplicate results
