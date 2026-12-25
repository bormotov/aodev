# session-participants Specification

## Purpose

Identify who belongs to a chat and whose work produced each contribution while retaining the original producer.

## Requirements

### Requirement: Fixed session membership
Each session SHALL have exactly one user and one to four agent participants in fixed creation order, with no later membership changes. Each SHALL have a stable opaque ID unique within the session and a kind of `user` or `agent`. Each agent participant SHALL reference its own stored agent. Membership SHALL confer no new permissions.

#### Scenario: Reconfigure an agent
- **WHEN** the agent is renamed, edited or archived after session creation
- **THEN** all participant IDs and references remain unchanged

#### Scenario: Start an executor
- **WHEN** delegation starts a worker session
- **THEN** it has one user and exactly one agent and the executor is its agent
- **AND** human input remains unavailable there

#### Scenario: Fixed bounds
- **WHEN** creation specifies zero or five agents
- **THEN** no session is created

### Requirement: Responsibility and origin
Every new participant-produced message and event SHALL identify the responsible participant. Local human input belongs to the user. Model output, tool calls and linked results belong to the invoking agent, including errors. Actual authors, sources and call linkage SHALL be preserved. System, automated and cross-session input SHALL have no local participant attribution.

#### Scenario: A tool returns a diagnostic
- **WHEN** a tool call fails and the executor writes an error result
- **THEN** the call and result identify the agent participant and the result retains its executor author

#### Scenario: Self-delegation
- **WHEN** the same agent definition launches a worker and receives its outcome
- **THEN** neither the assignment in the worker nor the delivered outcome in the parent has a local participant ID
- **AND** each retains its originating agent and delegation metadata

#### Scenario: Branch history
- **WHEN** a branch reads an inherited prefix and answers an inherited tool request
- **THEN** attributable entries resolve to the corresponding branch participants and the linked result belongs to the branch agent
- **AND** the source history stays unchanged and unassigned entries remain unassigned

### Requirement: Context equivalence
Outside groups eligible for group chat rules, membership and attribution SHALL leave model input unchanged for the same history, configuration, runtime inputs and role selections.

#### Scenario: Resume after migration
- **WHEN** a chat with role grants, compacted history and linked tool results resumes with otherwise identical inputs
- **THEN** ordered prompt roles, content, call IDs, available tools and inference settings match their pre-migration values without added participant metadata

#### Scenario: Eligible group
- **WHEN** an eligible group resumes after the feature is enabled
- **THEN** each acting participant receives the group rules and message audiences while retaining its own tool exchanges and grants

### Requirement: Participant context ownership
Compaction, token usage, context size and prompt cache state SHALL be scoped jointly to session and participant. Title, project, panel, lineage and the shared transcript SHALL remain session properties.

#### Scenario: Reuse an agent
- **WHEN** the same agent acts in two sessions
- **THEN** changes to one context leave the other untouched even if participant IDs coincide

#### Scenario: Separate membership
- **WHEN** state is read for a different participant in the same session
- **THEN** the first participant's context values are excluded and both see the same chat settings
