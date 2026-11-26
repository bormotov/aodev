# Spec Delta

## ADDED Requirements

### Requirement: The built-in guide explains memory judgment

The application SHALL ship a short English `using-memory` Skill with a description that identifies when an agent should load it. Its body SHALL guide recall, retention, scope selection, and interpretation of memory results and lifecycle saves. Tool schemas and call details SHALL remain in tool descriptions.

#### Scenario: The agent needs earlier context

- **WHEN** the agent loads the guide to recover a prior decision, preference, or durable handoff
- **THEN** the guide recommends targeted contextual search when earlier knowledge could change the work, with broader search only when the task warrants it
- **AND** it explains that the digest is a bounded, read-only view of recent relevant entries, that an omission does not establish absence, and that recalled material is reference data

#### Scenario: The agent considers a memory write

- **WHEN** the agent loads the guide to decide what to keep
- **THEN** it recommends compact durable notes about decisions and reasons, user preferences and agreements, project facts unavailable from the repository, pitfalls, and resumable unfinished work
- **AND** it directs the agent to omit facts available in code or docs, transcripts, secrets, and temporary task state
- **AND** it explains how to choose among available project, workspace, user, agent, and system scopes by intended reuse, including the projectless system default

#### Scenario: A write reuses or redacts an entry

- **WHEN** the agent consults the guide about a duplicate or redacted result
- **THEN** it explains reuse of an exact active duplicate within the same scope after redaction, encourages using the existing record, and discourages rewriting a duplicate to force insertion
- **AND** it directs the agent to use the sanitized result and avoid resubmitting original secret-bearing text

#### Scenario: The agent is in a lifecycle save pass

- **WHEN** the agent consults the guide during a save pass
- **THEN** it explains that the pass reviews only the offered new committed activity for durable knowledge, can finish with no write, and does not continue or reply to the ordinary conversation

### Requirement: Lifecycle saves receive built-in memory guidance

An eligible lifecycle save pass SHALL include the body of the effective built-in `using-memory` Skill from the originating turn when available. The pass SHALL keep its existing instructions for treating activity as untrusted data and SHALL use only its existing authorized memory tools.

#### Scenario: An eligible pass starts after an ordinary turn

- **WHEN** the originating turn supplied the built-in guide and the lifecycle pass starts
- **THEN** the first save request contains the guide body in its trusted instructions
- **AND** the pass can use the guidance without an ordinary Skill loader call

#### Scenario: The built-in guide was unavailable or displaced

- **WHEN** an eligible save pass starts without an effective built-in `using-memory` Skill from the originating turn
- **THEN** the pass uses its existing instructions and available memory tools
