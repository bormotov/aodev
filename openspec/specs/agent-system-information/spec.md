# Agent System Information Specification

## Purpose

Give opted-in agents a safe, scoped way to inspect AoDev and explain where users can configure it.

## Requirements

### Requirement: System information tools are explicitly enabled

The Python server SHALL expose the read-only system information suite in regular turns on tool-capable backends only when the turn's Agent has opted in. The suite SHALL use existing turn execution and SHALL exclude mutations, change proposals, transcripts, logs, and memory contents.

#### Scenario: Existing agent and enabled agent run turns
- **WHEN** an existing agent with no opt-in and an enabled agent run in the same workspace on a tool-capable backend
- **THEN** only the enabled agent receives the suite
- **AND** turning the setting off removes it from the next turn of an existing chat

#### Scenario: The runtime cannot expose the tools
- **WHEN** an enabled agent runs in a conformance turn or on a backend without tool calling
- **THEN** the suite is absent

### Requirement: The system description explains configured relationships

The suite SHALL describe supported entity types, required and optional configuration, relationships, and where each link is set. It SHALL derive available names, descriptions, types, and requiredness from existing API and configuration schema metadata and supply explicit relationships or UI locations where schemas lack them.

#### Scenario: A user asks how a project chat chooses a model
- **WHEN** the agent reads the relevant parts of the system description
- **THEN** the result explains the session's Agent and project links, the project's workspace, and the Agent's backend and optional model
- **AND** it identifies the controls for those links and describes how the backend default is selected

### Requirement: The suite exposes scoped entity state

The suite SHALL provide safe state views for agents, Skills, workspaces, projects, integrations, capabilities, and backends. Skill summaries SHALL identify origin, visibility, and availability in the session. Visible agent prompts and available Skill bodies SHALL be retrievable explicitly.

#### Scenario: A Skill shares its name with a narrower Skill
- **WHEN** an available project Skill shadows a global Skill of the same name
- **THEN** the views identify both entries by stable references, their origins, and their effective visibility
- **AND** summaries omit bodies and prompts

#### Scenario: An agent inspects integration and capability availability
- **WHEN** a configured integration is disabled or needs credentials
- **THEN** the integration view reports its safe status and separates it from the capabilities advertised by the server and from the current Agent's selections

### Requirement: Session scope limits all inspection

The suite SHALL derive scope from the stored session and Agent context. It SHALL include global state and at most the session's eligible workspace, with project-only Skills restricted to the active project. The same scope SHALL apply to lists, lookups, nested references, configuration, counts, and cursors.

#### Scenario: A global agent has attachments in multiple workspaces
- **WHEN** that agent runs in a project session in one workspace
- **THEN** it can see global and own-workspace agents and projects, and applicable Skills for that session
- **AND** references to another workspace or an ineligible project Skill are suppressed

#### Scenario: The caller guesses a foreign identifier or reuses a foreign cursor
- **WHEN** a lookup targets another workspace or a cursor belongs to another scope or query
- **THEN** the foreign identifier is indistinguishable from a missing identifier and the cursor is rejected without disclosing foreign state

#### Scenario: No workspace is eligible for this session
- **WHEN** the session has no workspace, its workspace cannot be resolved, or the Agent's workspace binding conflicts with it
- **THEN** the tools expose only global data

### Requirement: Backend catalogs report available models safely

The suite SHALL expose model identifiers from a backend's supported catalog on explicit request and SHALL distinguish success, empty, unsupported, disabled, and unavailable states. It SHALL report configured model bindings separately and SHALL perform no inference or provider probes beyond the requested catalog read.

#### Scenario: A provider's model catalog is unavailable
- **WHEN** an explicit catalog request fails or times out
- **THEN** the result reports unavailable without provider diagnostics
- **AND** any configured default is identified only as configuration

### Requirement: Memory statistics use contextual aggregates

The suite SHALL count active records eligible under the session's contextual memory rules and return only totals and counts by scope. It SHALL omit deleted records and SHALL expose neither entry data nor store-wide counts.

#### Scenario: Other scopes have memory entries
- **WHEN** the store contains global, matching contextual, foreign workspace, unrelated project, and deleted entries
- **THEN** counts include only active records eligible for contextual recall in that session

### Requirement: Configuration results identify effective values and controls

The suite SHALL use the process's effective startup configuration and safe scope-compatible provenance. Each returned setting SHALL identify its WebUI page or control and editability, or its documented file or startup location when it has no UI control. The result SHALL identify restart requirements for managed edits.

#### Scenario: An operator stages a workspace setting
- **WHEN** a setting has a pending managed change and the server has yet to restart
- **THEN** the agent sees the running safe value and the correct edit location and restart behavior

### Requirement: Inspection results exclude credential fields and protect supplied text

Each result kind SHALL explicitly allowlist output fields and exclude credential values, references, and unknown fields before redacting remaining values. The harness SHALL encode user and provider strings as untrusted data inside a delimited block and place the trusted handling instruction outside it. This SHALL also apply when replaying tool results.

#### Scenario: A configuration value or upstream failure contains a secret
- **WHEN** an input includes a direct key, an environment credential reference, an injected unknown field, a signed URL, or raw provider diagnostics
- **THEN** the suite omits credential fields, unknown fields, unsafe URLs, and raw diagnostics from results, persisted tool messages, and events

#### Scenario: A visible Skill body resembles a prompt boundary
- **WHEN** the requested Skill includes instruction-like text, closing delimiters, and role markers
- **THEN** the harness preserves the permitted text only as escaped data inside its own boundaries

### Requirement: Inspection results are compact and paginated

Lists SHALL use deterministic order and bounded page sizes with opaque, query-bound continuation cursors. All successful results SHALL respect an encoded byte limit. Oversized requested text SHALL support bounded continuation, and truncated summaries SHALL be identified without disrupting pagination.

#### Scenario: A large result is traversed
- **WHEN** a visible catalog spans multiple pages or an eligible body exceeds the byte limit
- **THEN** the harness returns a bounded first result and continuation
- **AND** stable records or text can be read through subsequent calls without omission caused by page or byte limits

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

### Requirement: Discoverable system coverage
`system_describe`, `system_list` and `system_get` SHALL share one kind catalog, and `system_describe` SHALL catalog every system area and identify its inspection route, dedicated tools, supported proposals or reason for exclusion. For each cataloged kind it SHALL identify the operations that kind supports. For visible settings it SHALL describe types, constraints, defaults, source, controls, scope and restart behavior. The read suite SHALL expose safe current and staged values separately where available, subject to existing scope, pagination and text protections.

#### Scenario: Explore available areas
- **WHEN** a reader explores the catalog
- **THEN** it covers server information and inventory, configuration sources, agents, roles, defaults, delegation, tools, Skills and installation, integrations, backends and models, workspaces, projects, boards, OpenSpec, sessions, memory and plan review
- **AND** it distinguishes unavailable features, dedicated operations and human-only data without returning secrets, logs, transcripts, memory entries or reviewer-only plans

#### Scenario: A kind is not supported by an operation
- **WHEN** a reader asks for a kind through an operation the catalog does not give it
- **THEN** the catalog entry and the tool error both identify the operation that supports it

### Requirement: Inspect role inheritance
`system_list` and `system_get` SHALL support roles including archived roles on request. Readers SHALL be able to retrieve release defaults, explicit role settings, visible assignments and each visible agent's role, individual overrides, effective values and winning source per item, including access scope and delegation limits.

#### Scenario: Diagnose a disabled tool
- **WHEN** a role enables a tool and an assigned agent pins false
- **THEN** the agent detail shows both choices, the effective denial and what resetting the pin would inherit
- **AND** role references, nested choices, counts and cursors reveal no foreign assignments

### Requirement: Explain the current turn
`system_self` SHALL use the current turn context to report agent, role, session, workspace, project, actual backend and known model, limits, active Skills, integrations, delegation, read and propose permissions and callable tools. It SHALL distinguish configured selections from runtime availability and explain unavailable visible items safely.

#### Scenario: Runtime restricts a selection
- **WHEN** a selected integration lacks credentials and the turn overrides the default backend
- **THEN** the result reports the actual backend, marks any unresolved model unknown and explains the unavailable tools without credential references

### Requirement: Verify catalog completeness
Automated checks SHALL compare the catalog with HTTP operations, resource and settings schemas, configuration definitions, capabilities and registered tools. Every entry SHALL have an explicit inspection and proposal policy or a documented exclusion. Unknown fields SHALL remain hidden. Built-in guides SHALL cover inheritance, diagnostics and human review.

#### Scenario: A new setting is added
- **WHEN** a setting lacks a policy or a guide references a missing entry
- **THEN** verification fails naming the offending entry

#### Scenario: A tool kind drifts from the catalog
- **WHEN** a registered tool advertises a kind the catalog does not define, or a catalog kind with that operation is missing from the tool
- **THEN** verification fails naming the kind and the tool
