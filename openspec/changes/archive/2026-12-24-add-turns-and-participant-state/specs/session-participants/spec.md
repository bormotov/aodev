# Spec Delta

## ADDED Requirements

### Requirement: Participant context ownership
Compaction, token usage, context size and prompt cache state SHALL be scoped jointly to session and participant. Title, project, panel, lineage and the shared transcript SHALL remain session properties.

#### Scenario: Reuse an agent
- **WHEN** the same agent acts in two sessions
- **THEN** changes to one context leave the other untouched even if participant IDs coincide

#### Scenario: Separate membership
- **WHEN** state is read for a different participant in the same session
- **THEN** the first participant's context values are excluded and both see the same chat settings

