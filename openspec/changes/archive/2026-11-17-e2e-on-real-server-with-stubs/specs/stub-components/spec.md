# Spec Delta

## ADDED Requirements

### Requirement: The stub backend reports deterministic generation metadata

When a turn completes, the stub backend's completion MUST carry a stable model identifier, a finish
reason, and token usage, so the resulting assistant message's generation metadata is reproducible
across runs and can be asserted without a real model. The same request MUST always yield identical
generation metadata.

#### Scenario: Generation metadata is present on a reply

- **WHEN** the stub backend completes a normal text turn
- **THEN** the assistant message's generation names the backend and a stable model
- **AND** the generation reports a finish reason

#### Scenario: Generation metadata is deterministic

- **WHEN** the same request is sent twice
- **THEN** both turns report identical model, finish reason and usage

#### Scenario: Generation metadata accompanies a tool call

- **WHEN** the stub backend produces a tool call via `/tool <name> <rest>`
- **THEN** the assistant message carrying the tool call reports generation metadata
- **AND** that metadata is identical to a repeated run of the same request
