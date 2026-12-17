## MODIFIED Requirements

### Requirement: Agents opt in to submitting plans

The harness SHALL offer `submit_change_plan` only in eligible interactive regular server turns for an active, durable agent with effective proposal permission inherited or set on the agent, a tool-capable backend, a bound human reviewer, and durable plan storage. The opt-in SHALL default to false for new and existing agents. Tool execution SHALL enforce the same eligibility.

#### Scenario: An agent has never opted in

- **WHEN** an older or newly created agent has no effective proposal permission
- **THEN** its turn cannot submit a plan

#### Scenario: The turn cannot support human review

- **WHEN** a turn is non-interactive, conformance-only, CLI-only, or lacks a tool-capable backend, reviewer, or durable plan storage
- **THEN** it cannot submit a plan

### Requirement: Plans declare additions and references

A plan SHALL contain a bounded, nonempty list of keyed creations and configuration edits for supported targets. References SHALL identify eligible existing resources or items in the same plan. The system SHALL accept only the documented fields and SHALL reject security settings, credential fields, and recognized secrets in text. For agent model selection the referenced backend SHALL already be configured, and an explicit model SHALL identify an eligible exact model.

#### Scenario: A plan describes a related setup

- **WHEN** the plan creates a workspace, projects under it, a managed Skill, and a workspace-bound agent attached to that Skill
- **THEN** each item and reference has a stable identity within the plan

#### Scenario: The agent submits invalid fields or references

- **WHEN** an item supplies unknown fields, a security setting, a credential, an unknown backend or model, a duplicate item key or creation target, or an invalid reference
- **THEN** the tool returns safe item and field diagnostics and stores no pending plan
- **AND** an agent can submit a corrected plan

### Requirement: Plan scope and authority come from the proposer

The system SHALL derive plan authority from the stored agent, its eligible session context, and host policy. Creation or editing in an existing workspace SHALL be limited to the eligible workspace for that session. Creating a workspace, global agent, or global Skill SHALL require a global proposer and an explicit host-managed grant. The system SHALL enforce these limits on submission and application, without disclosing foreign resources.

#### Scenario: A workspace-bound agent proposes global additions

- **WHEN** the plan asks to create a global Skill, a global agent, or a new workspace
- **THEN** validation rejects those items

#### Scenario: A global agent provisions a new workspace

- **WHEN** the global proposer has the host-managed grant and a plan includes a new workspace
- **THEN** the plan can include its projects and workspace-bound agents

#### Scenario: Authority changes before approval

- **WHEN** the proposer loses proposal permission, the grant, or the eligible scope required for a pending addition
- **THEN** application reports the affected item as failed and leaves the target untouched

### Requirement: Review summaries describe the actual additions

The system SHALL derive a readable summary from the stored plan. It SHALL show proposed operations, item names, scopes, relative directories, model choices, Skill links, and reviewable prompt and Skill content. Agent-supplied text SHALL be displayed as inert data. Validation, summaries, and audit output SHALL exclude credentials and raw provider diagnostics.

#### Scenario: An instruction field contains markup

- **WHEN** a reviewer reads a plan whose system prompt or Skill body contains markup or a claim of approval
- **THEN** the summary presents it as plan content and confers no authority

### Requirement: Approval produces additive per-item outcomes

The system SHALL apply only approved creations and edits after human approval. For creation an existing item or destination SHALL produce a conflict and remain untouched. A reference to a new plan item SHALL resolve only when that item succeeds. The system SHALL report outcomes for every item, skip failed dependencies, and continue independent additions after partial failure.

#### Scenario: A collision occurs before application

- **WHEN** another operation creates a target for a pending item
- **THEN** application reports a conflict for that item and skips its dependents
- **AND** it applies eligible independent items

#### Scenario: A new item links to an existing resource explicitly

- **WHEN** an item references an eligible existing workspace or Skill by its validated reference
- **THEN** creating the new item leaves that resource untouched

### Requirement: Review detail exposes structured proposal items

Implementations supporting enhanced review SHALL advertise `change-plan-review` alongside `change-plans`. Plan detail and successful decision responses SHALL include an additive structured projection of the immutable proposal in proposal order, keyed by the same item keys as application outcomes. The existing plain-text summary SHALL remain available.

#### Scenario: A reviewer inspects a linked setup
- **WHEN** a reviewer fetches detail for a plan containing workspaces, projects, agents and Skills
- **THEN** each proposed item has a key, kind, name and its reviewable fields, including applicable scope and relative directories
- **AND** agent items include backend, explicit model or backend-default selection, system prompt, and Skill references
- **AND** Skill items include description and body
- **AND** references distinguish items in this plan, existing resource IDs and qualified Skill references
- **AND** the projection excludes credentials, raw provider diagnostics and absolute host target paths


### Requirement: Pending details preview current target conflicts

For enhanced review, a pending detail read SHALL report an advisory conflict assessment for each item using the server's current creation and edit preconditions. The read SHALL have no creation, approval, or journaling side effects. Application SHALL recheck current state independently of the preview.

#### Scenario: A target already exists before review
- **WHEN** a supported name or destination check finds an existing target whose conflict can be disclosed to the reviewer
- **THEN** detail marks the item as a conflict with a safe reason and marks its direct and transitive dependents as expected to skip
- **AND** an explicit reference to an eligible existing resource does not itself count as a conflict

#### Scenario: The reviewer cannot inspect a target
- **WHEN** a check would require inspecting or disclosing foreign resources, or current state cannot be checked safely
- **THEN** the assessment indicates that the check is unavailable for that item without exposing the foreign resource or its state
- **AND** the result for a restricted check does not vary with the existence of a foreign resource

#### Scenario: An eligible target has no detected conflict
- **WHEN** the supported checks find no conflict for an item
- **THEN** the assessment reports no conflict detected at review time

#### Scenario: A collision appears after preview
- **WHEN** the reviewer applies a plan after a target becomes occupied
- **THEN** application records the actual conflict and applicable dependency skips under the existing decision contract

## ADDED Requirements

### Requirement: Typed configuration proposals
`submit_change_plan` SHALL support creating roles and assigning them, pinning and resetting settings and proposing permitted creations and edits for agents, managed Skills, projects, workspaces, backends, integrations, session settings and managed server configuration wherever supported by the resource contract. Proposals SHALL exclude deletion, credentials, host policy, security controls and arbitrary commands.

#### Scenario: Assign a new role
- **WHEN** an authorized agent proposes a role and an existing agent's assignment to it with a pin reset
- **THEN** the assignment depends on successful creation and submission changes neither target

### Requirement: Review exact edits
Supporting servers SHALL advertise `change-plan-edits`. Reviewer-only HTTP detail and WebUI pending and applied views SHALL show immutable safe before and after values, explicit versus inherited choices, affected resources and restart effects. Only the bound human SHALL approve the exact stored plan through a trusted decision that acknowledges edit support. Legacy approval without that acknowledgment SHALL leave edit plans pending.

#### Scenario: Review a shared role
- **WHEN** a reviewer opens a role edit
- **THEN** the preview distinguishes affected agents from pinned exceptions and shows effective changes
- **AND** declining leaves all settings untouched

### Requirement: Preserve authority across edits
Submission and application SHALL enforce current scope, explicit host authorization for global operations, resource policy and durable ceilings. The server SHALL reject direct and indirect self-escalation including role changes, resets, delegation and combined effects. It SHALL withhold inaccessible references and current values from unauthorized proposers.

#### Scenario: Reset expands proposer authority
- **WHEN** a reset combined with a shared role edit would grant the proposer additional tools
- **THEN** submission rejects the plan even if each operation appears safe in isolation

### Requirement: Conditional durable updates
Application SHALL recheck reviewed state including inherited inputs and affected membership atomically with each edit. Stale edits SHALL conflict without overwriting changes. Lost authority SHALL fail closed. Edit outcomes SHALL distinguish successful updates, conflicts, failures and skipped dependencies, survive restart and preserve the original review and audit history.

#### Scenario: Concurrent edit during review
- **WHEN** a role gains an assignment after preview and the reviewer approves the stored plan
- **THEN** the role edit conflicts, dependent items skip and independent authorized items can proceed

#### Scenario: Interrupted update
- **WHEN** application resumes after a saved edit
- **THEN** the edit is recorded once and unrelated later changes are preserved
