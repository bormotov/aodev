# Spec Delta

## ADDED Requirements

### Requirement: Participant checkpoint publication
Explicit compaction SHALL read and replace only the acting participant's summary and boundary, committing them with the success event. It SHALL retain the session reservation rules, original transcript, memory coverage and single-agent outcomes.

#### Scenario: Continue a compacted chat
- **WHEN** compaction succeeds and the agent continues
- **THEN** the model sees that participant's summary and retained suffix and no other participant's checkpoint changes

#### Scenario: Publication fails
- **WHEN** a checkpoint cannot commit with its success event
- **THEN** the previous summary and boundary remain in effect and no success is reported
