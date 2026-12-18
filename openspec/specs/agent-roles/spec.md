# agent-roles Specification

## Purpose

Let operators share capability settings across agents while retaining explicit exceptions and tracking version defaults.

## Requirements

### Requirement: Operators manage global roles
The system SHALL start with no roles. Operators SHALL be able to create, list, inspect, rename, edit, duplicate and archive global user roles and restore archived ones. Each role SHALL have a stable globally unique opaque ID and a trimmed nonblank name unique among active roles with case-sensitive comparison.

#### Scenario: Duplicate a role
- **WHEN** an operator duplicates an active or archived role under a free name
- **THEN** an independent active role receives a new ID and the same explicit settings without any assignments

#### Scenario: Restore after name reuse
- **WHEN** another active role has taken the archived name
- **THEN** restoration conflicts until a free name is supplied and successful restoration preserves the ID

### Requirement: Referenced roles stay active
Archival SHALL conflict while any active or archived agent references the role, including across workspaces. Operators SHALL be able to inspect all references. Archived roles SHALL remain readable and unavailable for editing or assignment. Physical deletion SHALL be unavailable.

#### Scenario: Race with assignment
- **WHEN** archival races with assignment of the last unreferenced role
- **THEN** only one operation succeeds and no agent references an archived role

#### Scenario: Archived agent retains its role
- **WHEN** only an archived agent uses a role
- **THEN** archival fails and the reference list identifies the archived agent

### Requirement: Each setting inherits independently
The server SHALL apply read-only release defaults, optional role overrides, then agent overrides per item. This covers Skills, integrations, individual tools and the four memory permissions, system information, memory event saving, delegation executors and limits, and one access scope. Roles SHALL exclude agent identity, prompt, backend, model and maximum steps.

#### Scenario: Pin a matching value
- **WHEN** an operator explicitly saves a value equal to the inherited value and the parent later changes
- **THEN** the saved value persists until reset, including explicit false

#### Scenario: New catalog entry
- **WHEN** an item appears after a bulk operation or a release changes a default
- **THEN** every layer without an explicit choice for that item inherits the new value

### Requirement: Defaults follow the existing creation experience
The server SHALL select built-in and system Skills plus workspace and project Skills for the applicable workspace binding, all native integrations, all four memory permissions (read, add, update, delete) and system information by default when supported. Delegation SHALL start with no executors, three concurrent assignments and depth two. MCP integrations SHALL default to off. Existing runtime feature gates SHALL remain authoritative.

#### Scenario: Selected but unavailable integration
- **WHEN** a native integration has no usable credentials
- **THEN** its default selection remains on and its tools are unavailable

#### Scenario: Override read as a group
- **WHEN** a role disables read and an agent resets its read override
- **THEN** the agent inherits that denial for list, search and direct read while its write permissions resolve independently

#### Scenario: Inherit an explicit MCP grant
- **WHEN** a role enables an MCP connection and an agent disables it
- **THEN** that agent loses access until reset restores the role grant
- **AND** another connection added later remains off at both layers

### Requirement: One scope covers the agent
The configured scope SHALL be everywhere, current workspace or current session project, with no per-operation or session override. Role availability SHALL be global. Scope SHALL express intended access independently of agent listing and SHALL NOT imply stronger isolation than the runtime supports.

#### Scenario: Same role across two projects
- **WHEN** an agent with project scope runs in sessions for projects A and B
- **THEN** the intended target follows each session and no project identity is stored in the role

### Requirement: Examples teach role setup
Documentation SHALL show architect, developer, tester, reviewer, project manager and researcher as worked user configurations including scopes, capabilities, exceptions and reset.

#### Scenario: Follow an example
- **WHEN** an operator follows the reviewer example on a clean installation
- **THEN** the guide explains how to create and assign it without relying on seeded roles

### Requirement: Show the complete Skill settings catalog
The agent and role editors SHALL show every Skill in the applicable catalog, including disabled Skills and built-in Skills, with its qualified reference and inherited and editable values. An agent without a role SHALL inherit system defaults and retain access to all Skill controls. Explicit exclusions SHALL remain visible until reset.

#### Scenario: Edit an agent without a role
- **WHEN** the catalog contains enabled and disabled Skills and the agent has no role
- **THEN** the editor displays both sets and allows an agent override or reset for each Skill

#### Scenario: Inspect a role exclusion
- **WHEN** a role disables a Skill and the agent inherits the role
- **THEN** the Skill remains visible with the role and agent values off

### Requirement: Respect Skill exclusions for automatic guides
Automatic guide inclusion SHALL respect an effective explicit Skill exclusion from the role or agent layer. Resetting the exclusion SHALL restore normal eligibility for automatic inclusion.

#### Scenario: Exclude a system guide
- **WHEN** an agent explicitly disables a built-in system guide
- **THEN** the guide is not automatically offered for the turn even if system information is available

### Requirement: Independent system permissions
The roles and agents HTTP settings and WebUI SHALL expose exactly two independent system management permissions, read through system information and propose through change plans. Both SHALL follow per-item defaults, role overrides, explicit agent pins and reset. Proposal permission SHALL default to false. Existing effective grants and denials SHALL survive upgrade. Runtime gates and durable ceilings SHALL remain authoritative.

#### Scenario: Override and reset
- **WHEN** a role grants both permissions and an agent explicitly disables proposals
- **THEN** eligible turns offer only inspection until the pin is reset, after which both are eligible

#### Scenario: Propose without reading
- **WHEN** an agent has only proposal permission
- **THEN** an eligible turn can submit a plan using supplied references without inspection tools, current values or privileged diagnostics

#### Scenario: Neither permission
- **WHEN** both permissions are disabled
- **THEN** neither suite is callable even if individual tool selections are enabled
- **AND** no combination grants application or approval authority
