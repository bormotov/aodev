# Spec Delta

## MODIFIED Requirements

### Requirement: Base path and content conventions

The default API base path SHALL be `/v1`. The versioned Memory write operations SHALL use `/v2`. Request and response bodies SHALL be JSON in UTF-8, except the event stream which uses `text/event-stream`.

#### Scenario: Base path is /v1

- **WHEN** `openapi.yaml` is parsed
- **THEN** the versioned Memory write operations resolve under `/v2` and the other operations under `/v1`

#### Scenario: Event stream uses text/event-stream

- **WHEN** the `streamTurnEvents` operation is inspected
- **THEN** its response content type is `text/event-stream`

### Requirement: Evolution inside v1 is additive only

Changes inside `v1` SHALL be additive only, with the explicit retirement of the two superseded Memory write operations at the v2 Memory cutover. Clients MUST ignore unknown response fields, unknown event types and unknown content part types. Request bodies SHALL be strict (`additionalProperties: false`).

#### Scenario: Clients ignore unknown fields

- **WHEN** a response contains a field the client does not know
- **THEN** the client ignores it without error

#### Scenario: Request bodies are strict

- **WHEN** a client sends a write payload containing an unknown field to an active operation
- **THEN** the request is rejected

## ADDED Requirements

### Requirement: Memory v2 writes replace retired v1 operations

Servers advertising `memory-write-v2` SHALL serve POST `/v2/memory/entries`, POST `/v2/sessions/{session_id}/memory/entries`, and PATCH `/v2/memory/entries/{entry_id}`. They SHALL retire POST `/v1/memory/entries` and PATCH `/v1/memory/entries/{entry_id}` as part of the same cutover and return `410 memory_write_version_retired` for authorized requests to those operations. Existing v1 Memory reads and soft deletion SHALL remain available.

#### Scenario: Create in resolved session context

- **WHEN** a client posts valid text and optional metadata to the v2 session memory collection
- **THEN** the URL's session ID selects an accessible stored session whose resolved context the harness uses to create or deduplicate the entry

#### Scenario: Attempt a superseded v1 write

- **WHEN** an authorized client calls the retired v1 POST or PATCH on a server advertising `memory-write-v2`
- **THEN** it receives `410 memory_write_version_retired` as a problem document identifying the v2 replacement
- **AND** the memory store receives no mutation

#### Scenario: Read across API versions

- **WHEN** an entry is created through v2 and a client uses its ID with the existing v1 read selectors or soft-delete endpoint
- **THEN** the v1 operation addresses the same entry and applies its existing visibility or deletion rules
