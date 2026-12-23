# Spec Delta

## ADDED Requirements

### Requirement: Session membership representation
Every full Session response SHALL include `session_participants` with exactly two records carrying opaque `id` and `kind` (`user` or `agent`). Only the agent record SHALL include `agent_id` and, with `session-roles`, `session_role_ids` matching the session fields. The existing author-derived `participants`, viewer, agent and role representations SHALL retain their semantics.

#### Scenario: Empty session and later tool use
- **WHEN** a client creates an empty chat, runs a tool and lists, retrieves or renames the session
- **THEN** the new list always contains the same pair while the legacy list starts with the configured agent and grows to include all persisted authors

#### Scenario: Strict input
- **WHEN** a client supplies `session_participants` in creation or patch input or `participant_id` in turn input
- **THEN** the server rejects the unknown field with 400 validation_error and makes no change

### Requirement: Participant references in history and streams
Messages, output tool calls and participant-produced turn and session events SHALL expose `participant_id` referencing the corresponding session membership. Unassigned records SHALL omit it. Embedded messages, paginated history and replay SHALL agree. Existing author, source, tool, sequence and event identities SHALL remain intact.

#### Scenario: Tool round trip
- **WHEN** a client resumes at a model delta and later reads the assistant call and result in history
- **THEN** the delta, assistant response, call, tool events and result all identify the agent participant
- **AND** the tool result retains its own producer

#### Scenario: Different producers
- **WHEN** a user submits a template command and the turn recalls memory
- **THEN** the invocation event and corresponding user message identify the user participant
- **AND** the recall retains its memory author without a participant ID

#### Scenario: Automated updates
- **WHEN** a session receives a project-wide board refresh notice
- **THEN** the event omits the participant ID
