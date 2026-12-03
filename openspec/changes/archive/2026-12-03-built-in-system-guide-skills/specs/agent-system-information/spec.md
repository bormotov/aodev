# Spec Delta

## ADDED Requirements

### Requirement: Eligible turns offer built-in system guides on demand

When the read-only system information suite is callable in a regular HTTP turn, the server SHALL offer each available built-in system guide through the normal on-demand Skill mechanism. The server SHALL resolve guides from the effective built-in roots and yield to an already effective same-name Skill. Automatic inclusion SHALL be scoped to the turn.

#### Scenario: Clean installation and upgrade

- **WHEN** an opted-in Agent runs a tool-capable turn on a clean or upgraded installation using the default built-in root
- **THEN** each guide without an effective namesake appears by name and description and its body can be loaded on demand
- **AND** this works in existing chats without changing saved Agent or session Skill references

#### Scenario: System information is unavailable in the turn

- **WHEN** the Agent has no opt-in, the backend lacks tool calling, or the suite is unavailable in the current runtime, including CLI and conformance
- **THEN** the guides are absent from automatic inclusion
- **AND** ordinary explicit Skill resolution continues to apply

#### Scenario: A namesake already wins or a configured root omits a guide

- **WHEN** the turn has an effective Skill with the same name as a guide, or no effective built-in root supplies a guide
- **THEN** the already effective definition remains the only offered entry of that name, if any
- **AND** other eligible guides remain available

### Requirement: System guides teach concrete user actions

The installed guides SHALL cover system organization, Agents and Skills, projects and workspaces, memory, and integrations and capabilities in separate short topics. Each description SHALL state when to load it. Each body SHALL explain stable relationships and where the user can act, and SHALL direct the model to the read-only tool suite for current state and reference data.

#### Scenario: A user asks why an Agent cannot use a Skill

- **WHEN** the model loads the relevant guide to answer the question
- **THEN** the guide explains how to check scope, attachment, and effective resolution and points to the appropriate controls and inspection tools

#### Scenario: A user asks where to configure a backend

- **WHEN** the model loads the relevant guide
- **THEN** the guide explains where the user configures the backend and selects it on an Agent
- **AND** it directs the model to inspect the running backend, configuration, or catalog for instance-specific facts

### Requirement: Guide references and beginner answers are verified

Automated verification SHALL check setting, section, and tool names cited in the shipped guides against current definitions. The project SHALL retain 10–15 repeatable beginner scenarios with expected answers and run them on the smallest available supported inference model that can complete the required tool round trip.

#### Scenario: A cited identifier drifts

- **WHEN** a guide cites a setting, section, or tool that is missing from its defining surface
- **THEN** the automated check fails and identifies the guide and reference

#### Scenario: Beginner questions are evaluated on a real model

- **WHEN** the scenario set runs through regular HTTP turns with disposable state and system information enabled
- **THEN** every answer is checked against the scenario's expected facts and actions
- **AND** the results record the model, backend, relevant tool and Skill use, and the outcome of each case
