# Spec Delta

## ADDED Requirements

### Requirement: Accounting follows the acting context
The system SHALL attribute reported usage once per completed model step to the acting participant and keep the latest measured context size distinct from cumulative usage. Unreported counts SHALL remain unknown. History measurements SHALL use the same participant view as generation.

#### Scenario: Resume after a tool step
- **WHEN** a completed model step reports usage before a pause and a second step runs after recovery
- **THEN** each reported count contributes once and the latest context measurement reflects the resumed view

### Requirement: Prompt cache continuity
Reusable prompt state SHALL be isolated by session and participant while preserving backend validity rules. Turn and ownership metadata MUST NOT alter provider prompts or invalidate otherwise reusable prefixes.

#### Scenario: Consecutive turns
- **WHEN** two turns with distinct IDs use the same eligible prefix in an existing single-agent chat
- **THEN** provider input and cache eligibility match the equivalent execution before migration
