# Agent Change Plans Specification

## Purpose

Let an agent prepare a declarative setup for the user to review and approve, with durable records of the proposed additions and their outcomes.

## Requirements

### Requirement: Agents opt in to submitting plans

The harness SHALL offer `submit_change_plan` only in eligible interactive regular server turns for an active, durable agent with an explicit per-agent opt-in, a tool-capable backend, a bound human reviewer, and durable plan storage. The opt-in SHALL default to false for new and existing agents. Tool execution SHALL enforce the same eligibility.

#### Scenario: An agent has never opted in

- **WHEN** an older or newly created agent has no explicit opt-in
- **THEN** its turn cannot submit a plan

#### Scenario: The turn cannot support human review

- **WHEN** a turn is non-interactive, conformance-only, CLI-only, or lacks a tool-capable backend, reviewer, or durable plan storage
- **THEN** it cannot submit a plan

### Requirement: Plans declare additions and references

A plan SHALL contain a bounded, nonempty list of keyed create items for workspaces, projects, agents, and managed global Skills. References SHALL identify eligible existing resources or items in the same plan. The system SHALL accept only the documented fields and SHALL reject security settings, credential fields, and recognized secrets in text. The referenced backend SHALL already be configured, and an explicit model SHALL identify an eligible exact model.

#### Scenario: A plan describes a related setup

- **WHEN** the plan creates a workspace, projects under it, a managed Skill, and a workspace-bound agent attached to that Skill
- **THEN** each item and reference has a stable identity within the plan

#### Scenario: The agent submits invalid fields or references

- **WHEN** an item supplies unknown fields, a security setting, a credential, an unknown backend or model, a duplicate item key or creation target, or an invalid reference
- **THEN** the tool returns safe item and field diagnostics and stores no pending plan
- **AND** an agent can submit a corrected plan

### Requirement: Plan scope and authority come from the proposer

The system SHALL derive plan authority from the stored agent, its eligible session context, and host policy. Creation in an existing workspace SHALL be limited to the eligible workspace for that session. Creating a workspace, global agent, or global Skill SHALL require a global proposer and an explicit host-managed grant. The system SHALL enforce these limits on submission and application, without disclosing foreign resources.

#### Scenario: A workspace-bound agent proposes global additions

- **WHEN** the plan asks to create a global Skill, a global agent, or a new workspace
- **THEN** validation rejects those items

#### Scenario: A global agent provisions a new workspace

- **WHEN** the global proposer has the host-managed grant and a plan includes a new workspace
- **THEN** the plan can include its projects and workspace-bound agents

#### Scenario: Authority changes before approval

- **WHEN** the proposer loses the opt-in, the grant, or the eligible scope required for a pending addition
- **THEN** application reports the affected item as failed and creates no resource for it

### Requirement: Plan-created agents cannot acquire new privileges

The system SHALL limit a plan-created agent's effective tools, capabilities, and resource access to the authority permitted by the plan and held by the proposer. This limit SHALL persist across restarts and apply each time the created agent runs. Skill references SHALL be visible in permitted proposer and target contexts. A plan SHALL grant neither plan submission nor host-managed creation authority.

#### Scenario: Host defaults would give the new agent additional tools

- **WHEN** a plan-created agent starts a turn after restart with a backend or host configuration that normally exposes additional tools
- **THEN** only plan-permitted capabilities within its authority ceiling are available
- **AND** prompts and attached Skills cannot expand that ceiling

### Requirement: Valid plans remain pending for explicit human approval

The system SHALL store validated plans with an immutable payload, plan identity, proposer identity, session and turn, and a bound human reviewer. Only that reviewer SHALL be able to approve the exact stored plan through a trusted human action. Approval SHALL be distinct from conversation and agent tool results. Submitting a plan SHALL leave the proposed resources and directories untouched.

#### Scenario: A pending plan survives restart

- **WHEN** the system restarts after a successful submission
- **THEN** the pending plan and its summary can be retrieved in the originating session

#### Scenario: A caller attempts to substitute or approve a plan

- **WHEN** an agent, a different human, a conversational reply, or an approval carrying replacement items attempts to apply a plan
- **THEN** the system leaves the plan pending and applies no items

### Requirement: Review summaries describe the actual additions

The system SHALL derive a readable summary from the stored plan. It SHALL show proposed item names, scopes, relative directories, model choices, Skill links, and reviewable prompt and Skill content. Agent-supplied text SHALL be displayed as inert data. Validation, summaries, and audit output SHALL exclude credentials and raw provider diagnostics.

#### Scenario: An instruction field contains markup

- **WHEN** a reviewer reads a plan whose system prompt or Skill body contains markup or a claim of approval
- **THEN** the summary presents it as plan content and confers no authority

### Requirement: Workspace and project directory creation stays contained

The system SHALL exclusively create each new workspace directory beneath a trusted host-configured parent and durably register its identity and directory. Project directories SHALL be created exclusively and strictly inside the owning workspace using relative paths. The system SHALL validate containment again during creation and reject traversal, unsafe links, changed roots, and existing destination entries.

#### Scenario: The host parent is unavailable

- **WHEN** a plan requests a new workspace and no usable parent is configured
- **THEN** validation rejects the workspace item

#### Scenario: A path changes while a plan is pending

- **WHEN** a path component has become a symbolic link or the trusted root no longer matches at application
- **THEN** the system reports failure and writes nothing outside the eligible root

### Requirement: Approval produces additive per-item outcomes

The system SHALL apply only creations after approval. An existing item or destination SHALL produce a conflict and remain untouched. A reference to a new plan item SHALL resolve only when that item succeeds. The system SHALL report outcomes for every item, skip failed dependencies, and continue independent additions after partial failure.

#### Scenario: A collision occurs before application

- **WHEN** another operation creates a target for a pending item
- **THEN** application reports a conflict for that item and skips its dependents
- **AND** it applies eligible independent items

#### Scenario: A new item links to an existing resource explicitly

- **WHEN** an item references an eligible existing workspace or Skill by its validated reference
- **THEN** creating the new item leaves that resource untouched

### Requirement: Application is repeatable and auditable

The system SHALL durably record the approver before applying items and retain the result of each item, including any persistent filesystem effect. Repeated or concurrent approval of the same plan SHALL reuse the original approval and existing progress or outcomes. Recovery SHALL distinguish effects of that approval from unrelated conflicts. Audit history SHALL identify who proposed and approved the plan, what changed, and all terminal item outcomes.

#### Scenario: Application stops partway through

- **WHEN** a process interruption occurs between operations or during a directory operation
- **THEN** recovery uses the existing approval and reconciles effects before resuming
- **AND** it preserves successful additions, avoids duplicates, and reports any partial failure

#### Scenario: A completed plan is approved again

- **WHEN** the same approver repeats approval after the plan reaches a terminal state
- **THEN** the system returns the stored outcomes without applying items again
