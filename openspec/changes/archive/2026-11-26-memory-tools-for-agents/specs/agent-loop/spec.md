# Spec Delta

## MODIFIED Requirements

### Requirement: Turns are read-only with respect to memory

A turn SHALL write to memory only through an explicit call to an enabled memory mutation tool. Automatic recall and normal turn completion SHALL remain read-only with respect to memory.

#### Scenario: Completed turn stores nothing

- **WHEN** a turn finishes successfully without invoking a memory mutation tool
- **THEN** no memory record is written

#### Scenario: A tool writes memory

- **WHEN** a turn successfully invokes an enabled memory mutation tool
- **THEN** the change commits through the normal tool execution path
- **AND** a later failure or cancellation of the turn leaves the committed change intact

## ADDED Requirements

### Requirement: Turns expose only enabled and available memory tools

A turn SHALL capture its agent's memory tool selections at start. In a tool-capable backend mode the harness SHALL advertise and allow invocation of selected tools supported by the configured memory service. Memory tools SHALL use the usual execution, step budgeting, error reporting, events, and tool authorship for that mode.

#### Scenario: The agent's tool selection changes

- **WHEN** an operator disables a memory tool during a running turn
- **THEN** the running turn retains its captured selection and the next turn excludes that tool from both advertisement and invocation

#### Scenario: The runtime cannot execute memory tools

- **WHEN** the backend has no tool support or the turn runs in the conformance or ephemeral CLI profile
- **THEN** memory tools are unavailable for the turn even if selected on the agent
