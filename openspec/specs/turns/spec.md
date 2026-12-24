# turns Specification

## Purpose

Identify the agent execution behind each contribution and retain its outcome independently of the connection.

## Requirements

### Requirement: One record per admitted agent run
Each admitted agent run SHALL have one durable opaque turn ID, session, acting agent participant, start time and status. It SHALL retain the backend, model when known and effective roles used, including resolved settings. Later edits MUST NOT change this record. A session SHALL have at most one active turn across entry points.

#### Scenario: Change roles after execution
- **WHEN** a CLI or HTTP run uses an override and overlapping agent and session roles and those roles are subsequently edited
- **THEN** the stored run retains its actual model selection and original effective settings with each active role counted once

#### Scenario: Resume an existing wait
- **WHEN** an accepted answer resumes a suspended turn
- **THEN** execution continues under the original ID and captured settings without admitting a competing run

### Requirement: Execution links preserve authorship
All messages and events produced by a run and its admitted input SHALL carry its ID independently of authorship. Unrelated activity MUST NOT acquire the active ID.

#### Scenario: Branch answer
- **WHEN** a branch answers an inherited tool call
- **THEN** the local result and subsequent output identify the fresh branch turn and inherited messages retain their original links or lack thereof

#### Scenario: Tool exchange
- **WHEN** a user submits input and the agent invokes a tool
- **THEN** input, calls, results, reply and associated events share one turn ID while preserving distinct producer and participant identities

### Requirement: A terminal outcome belongs to one execution
A turn SHALL transition from running exactly once to finished, failed or cancelled with an end time. Failure details SHALL belong to that turn. Cancellation MUST NOT discard committed history.

#### Scenario: Failure before inference
- **WHEN** an admitted run fails before resolving a model
- **THEN** its failed record retains the actor, reason, detail and end time without a fabricated model and the session accepts a new run
