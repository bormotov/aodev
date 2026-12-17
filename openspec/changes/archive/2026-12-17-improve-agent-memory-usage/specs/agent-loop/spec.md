# Spec Delta

## MODIFIED Requirements

### Requirement: Turns expose only enabled and available memory tools

A turn SHALL capture its agent's memory permissions at start. In a tool-capable backend mode the harness SHALL advertise and allow invocation of tools granted by those permissions and supported by the configured memory service. Memory tools SHALL use the usual execution, step budgeting, error reporting, events, and tool authorship for that mode.

#### Scenario: The agent's tool selection changes

- **WHEN** an operator disables a memory tool during a running turn
- **THEN** the running turn retains its captured selection and the next turn excludes that tool from both advertisement and invocation

#### Scenario: The runtime cannot execute memory tools

- **WHEN** the backend has no tool support or the turn runs in the conformance or ephemeral CLI profile
- **THEN** memory tools are unavailable for the turn even if selected on the agent

#### Scenario: A single grant enables browsing
- **WHEN** a regular tool-capable turn with durable memory has only `memory_read`
- **THEN** its callable memory tools are exactly `memory_list`, `memory_search` and `memory_read` in client and native modes

#### Scenario: No explicit reading
- **WHEN** read is disabled but an automatic digest is enabled
- **THEN** none of the three read tools can be called and digest eligibility stays unchanged
- **AND** each selected mutation remains independently callable when supported
