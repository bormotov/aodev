# Apple Foundation Models Specification

## Purpose

Provide local Apple Foundation Models inference with reusable conversations and native tool execution on supported devices.

## Requirements

### Requirement: Apple backend availability

The `apple-fm` backend SHALL be enabled in code defaults. At startup the application SHALL check platform and SDK eligibility for configured-enabled Apple backends and disable them for the current run if a prerequisite is unavailable. The configured backend and its saved options SHALL retain their configured values. Backend checks SHALL report actionable availability information for missing prerequisites or an unavailable model.

#### Scenario: Unavailable model

- **WHEN** the Apple model is unavailable for a configured-enabled backend
- **THEN** the backend check reports `unavailable` and the reported reason

#### Scenario: Unsupported platform or missing SDK

- **WHEN** a configured-enabled Apple backend fails its startup platform or SDK check
- **THEN** regular startup continues
- **AND** the backend cannot run in that process and its readiness check reports the reason
- **AND** the disablement is not persisted

#### Scenario: Apple backend is disabled in configuration

- **WHEN** startup resolves `enabled = false` for an Apple backend
- **THEN** startup skips its platform and SDK checks and readiness reports the configuration reason
- **AND** a subsequent startup with `enabled = true` performs the prerequisite checks

### Requirement: Stateful conversation reuse

The backend SHALL retain a bounded least-recently-used cache of sessions keyed by backend and
conversation, defaulting to 16. The supplied history remains authoritative and divergent history,
tool configuration, system instructions or recalled memory SHALL trigger reconstruction.

#### Scenario: Matching history
- **WHEN** a later request matches the session's absorbed history, instructions, memory and tool set
- **THEN** the backend reuses the session and sends the new prompt

#### Scenario: Divergence or eviction
- **WHEN** history was edited, tools or recalled memory changed, a backend was switched, a process
  restarted or the cache entry was evicted
- **THEN** the backend reconstructs the session from authoritative history
- **AND** reconstruction failure is reported as a backend error

#### Scenario: Failed or cancelled turn
- **WHEN** a generation fails or is cancelled
- **THEN** its cached session is discarded before another request

### Requirement: Instructions and recalled memory

The agent system prompt SHALL become session instructions; per-turn recalled memory SHALL be
included as a labelled preamble to that turn's prompt.

#### Scenario: Memory changes between turns
- **WHEN** recalled memory changes for a subsequent user message
- **THEN** the new prompt includes the current memory without changing persistent instructions

### Requirement: Streaming and cancellation

The SDK yields ordered text deltas, which SHALL be forwarded as streamed deltas. Stream content
that is neither text nor a tool call SHALL fail with `bad_response`. Cancellation SHALL stop
consuming the SDK stream, discard the cached session and release the generation lock.

#### Scenario: Unexpected stream content
- **WHEN** the stream yields content that is neither text nor a tool call
- **THEN** the turn fails with `bad_response`

#### Scenario: Cancelled generation
- **WHEN** a turn is cancelled while the SDK is streaming
- **THEN** the cached session is discarded and the generation lock is released

### Requirement: Native tool support

Supported tool schemas SHALL be offered to the model and tool invocations SHALL use the loop-owned
executor. Unsupported schemas SHALL be omitted with a warning naming the tool. Tool execution
failures SHALL be returned as error text to the model.

#### Scenario: Tool failure
- **WHEN** a native tool invocation fails
- **THEN** the model receives an error text result and can continue

### Requirement: Serialized generation and metadata

Generations SHALL be serialized across Apple sessions. Temperature and maximum tokens SHALL map to
supported generation options; successful generation metadata SHALL identify the backend and model,
duration, and available finish reason, without token usage.

#### Scenario: Concurrent requests
- **WHEN** two Apple generations overlap
- **THEN** only one runs at a time and waiting duration is logged

### Requirement: Transcript fixture export

Development tooling SHALL provide an `apple-fm export-transcript` command that runs a real session
and exports its SDK transcript JSON for fixture capture.

#### Scenario: Capture a transcript
- **WHEN** the command completes on a supported configured machine
- **THEN** it writes the real SDK transcript JSON to the requested file
