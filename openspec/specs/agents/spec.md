# Agents Specification

## Purpose

Provides persistent agent identity and configuration that sessions can reference and that later agent features can extend.

## Requirements

### Requirement: Agents have durable identity and configuration

The domain SHALL support creating, reading, and updating agent records with an opaque ID, name, backend ID, model reference, system prompt, optional project label, optional workspace binding, and explicit Skill attachments. The ID SHALL remain stable through edits. The project label SHALL be stored without affecting resolution or execution. Skills SHALL be attachable to multiple agents, and each agent SHALL be able to reference multiple Skills. Existing managed Skill ID attachments SHALL remain valid.

#### Scenario: Agent is edited and reopened

- **WHEN** an agent's configuration is edited and the persistent store is reopened
- **THEN** reading the agent by its original ID returns the edited values, including any project label, workspace binding, and attached Skills

#### Scenario: Backend supplies the model

- **WHEN** the backend does not expose a model choice or a legacy configuration has no recorded model
- **THEN** the model reference can represent use of the backend's default

#### Scenario: Skills are attached to multiple agents

- **WHEN** one skill is attached to more than one agent and an agent has multiple attached skills
- **THEN** each agent retains its own set of Skill references and the Skill remains available to each referencing agent in an eligible context

### Requirement: Agent scope limits Skill attachment visibility

Global agents SHALL be able to attach Skills visible from any workspace or project and from the system store, as well as built-in Skills. Workspace-bound agents SHALL be able to attach built-in and global Skills and Skills visible in their workspace or its projects. Updates to scope or attachments SHALL reject newly out-of-scope selections. A scope change SHALL reject retained scoped references outside the resulting agent scope.

#### Scenario: A workspace-bound agent selects a Skill

- **WHEN** one Skill is available only in a project of the agent's workspace and a different Skill is available only in another workspace
- **THEN** the first Skill can be attached and the second cannot

#### Scenario: A global agent selects Skills across workspaces

- **WHEN** a global agent attaches qualified references to the same name in two workspaces
- **THEN** both references are retained and each is usable only in its own eligible session context

#### Scenario: A session context is outside the agent's workspace

- **WHEN** a workspace-bound agent is evaluated in a session context outside its bound workspace
- **THEN** it cannot advertise or load disk Skills from that context

#### Scenario: Scope changes with attachments

- **WHEN** the agent moves to a different workspace and its proposed attachment list still includes a reference to the previous workspace
- **THEN** the scope and attachment changes are rejected together

#### Scenario: An agent changes workspace scope with a built-in attachment

- **WHEN** a valid scope change retains a qualified built-in reference
- **THEN** the reference stays attached and retains its built-in origin in the new scope

### Requirement: Only explicitly attached Skill names are used

An agent SHALL retain one ordered list of Skill references. Each qualified reference SHALL select a definition by name and scope. Existing bare-name and managed-ID attachments SHALL retain their name-based lookup behavior. The managed-ID form SHALL continue to track the managed record's current name. An unresolved stored attachment SHALL remain attached and SHALL be omitted from the effective set until it resolves. A selected ready integration can also contribute its configured Skill to the effective set without adding an entry to the agent's direct Skill references. The built-in memory guide SHALL also be eligible for automatic inclusion under the agent-loop memory guidance requirement, without modifying the agent's stored references.

#### Scenario: Skill availability differs by project

- **WHEN** a reference selects a Skill in one project and the same agent is used in another project
- **THEN** the reference remains stored and is unavailable for that turn

#### Scenario: A visible Skill is unattached

- **WHEN** a valid Skill is visible and neither a qualified or compatible legacy attachment, a selected ready integration, nor the automatic memory guide rule contributes that Skill
- **THEN** the Skill is excluded from the effective set

#### Scenario: Existing attachments survive migration

- **WHEN** persisted agents with managed-ID and bare-name attachments are migrated
- **THEN** their effective Skill order and name-based overrides are preserved, including for unresolved names that may resolve later
- **AND** a managed-ID attachment continues to follow the managed record's current name

#### Scenario: Automatic inclusion preserves saved settings

- **WHEN** a new or existing agent receives the memory guide automatically
- **THEN** Agent reads still report only its saved Skill references
- **AND** its saved memory tool selection is preserved

### Requirement: Referenced agents can be archived

The store SHALL support archival and SHALL reject hard deletion while any session references the agent, including after archival. An archived agent SHALL remain readable by ID and unavailable for new sessions that explicitly select it. The store SHALL allow deletion when no session references the agent.

#### Scenario: Archived agent remains attached

- **WHEN** a referenced agent is archived and deletion is attempted
- **THEN** deletion reports a conflict, the agent remains readable as archived, and its existing sessions can still resume

#### Scenario: Archive and session creation race

- **WHEN** archival races with creation of a session that explicitly selects the agent
- **THEN** either the session commits before archival or creation fails without storing a session

#### Scenario: Delete and session creation race

- **WHEN** hard deletion races with creation of a session that explicitly selects the agent
- **THEN** either the session commits and deletion conflicts, or deletion commits and creation fails

### Requirement: Agent records can be listed with cursor pagination

The store SHALL list agents in ascending opaque ID order with a bounded page size and opaque continuation cursor. It SHALL include archived records eligible in the active workspace and preserve continuation if a previously returned agent is updated or archived. Workspace eligibility SHALL be applied before pagination.

#### Scenario: An archived agent appears in the list
- **WHEN** an eligible agent is archived and the agent listing is retrieved
- **THEN** the agent is returned with its archived state

#### Scenario: An update between pages preserves ordering
- **WHEN** an agent on the first page is renamed or archived before the next page is read
- **THEN** the next page starts after the last ID of the first page

#### Scenario: Ineligible records fall between eligible records
- **WHEN** a client pages through agents and records from another workspace fall between eligible records
- **THEN** each page contains only eligible records and continuation reaches every eligible record in order

### Requirement: Managed agent names are checked atomically

Creating an agent through managed operations or assigning a different active name SHALL conflict if another active agent has the same name after trimming surrounding whitespace. Name comparison SHALL be case-sensitive. The check and write SHALL be atomic. Existing names and implicit inline provisioning SHALL remain compatible with stored history.

#### Scenario: Two managed creates race for an active name
- **WHEN** two managed creates request the same currently unused name concurrently
- **THEN** one succeeds and the other reports a conflict

#### Scenario: Archival releases a name
- **WHEN** the only active agent with a name has been archived
- **THEN** a new agent can use that name and receives a different ID

#### Scenario: Existing agents carry the same legacy name
- **WHEN** existing records share a name and one is updated without changing its name
- **THEN** the update can proceed and both existing IDs are preserved

### Requirement: Agent scope controls listing and new session selection

An agent SHALL be global or bound to exactly one workspace. Existing global agents SHALL remain global. A global agent SHALL be eligible in any workspace or without a workspace. A workspace-bound agent SHALL be eligible only when the active workspace matches its binding. Eligibility SHALL be checked when creating a new session by agent reference.

#### Scenario: An agent is used in different contexts
- **WHEN** the same agent records are evaluated in the bound workspace, a different workspace, and without a workspace
- **THEN** global agents are eligible in all three contexts and the workspace-bound agent is eligible only in its bound workspace

#### Scenario: Scope changes while selecting an agent
- **WHEN** an agent's scope changes concurrently with new session creation by reference
- **THEN** the session is created only if the agent is eligible at the point of creation

#### Scenario: Scope changes after a chat is created
- **WHEN** the scope of a referenced agent changes
- **THEN** existing chats keep their agent references and history and remain readable and resumable

### Requirement: Agents retain explicit memory tool selections

Each agent SHALL persist an independently selectable subset of `memory_read`, `memory_add`, `memory_update`, and `memory_delete`. Omission on create SHALL inherit role or release defaults. Omission on update SHALL preserve the selection and an empty array SHALL clear it. Unknown or duplicate names and null SHALL be rejected atomically.

#### Scenario: Agents have different permissions in the same project

- **WHEN** one agent has only read selected and another agent has all four permissions selected
- **THEN** the first agent can only list, search and read through memory tools while the second can also mutate memory

#### Scenario: A selection survives reopening

- **WHEN** an operator saves a selection and reopens the store
- **THEN** agent reads return the saved selection and a resumed session uses it on its next turn

### Requirement: Agents retain a memory save override

A supporting server SHALL advertise `agent-memory-save-events` and expose nullable boolean `memory_save_on_events` through authenticated Agent create, read, list, and patch operations. Null SHALL inherit the system default and booleans SHALL override it. Create omission and preexisting records SHALL inherit, and patch omission SHALL preserve the saved setting. Other types SHALL be rejected atomically.

#### Scenario: An agent changes from explicit to inherited

- **WHEN** an operator creates an agent with the override set to true and then patches it to null
- **THEN** Agent read and list return null for that agent
- **AND** the next turn resolves the override from the system default

#### Scenario: An unrelated patch or process restart preserves the override

- **WHEN** an agent with a false override receives a patch that omits the field and the store is reopened
- **THEN** the Agent read still returns false

#### Scenario: A malformed override is rejected

- **WHEN** an Agent patch supplies a string or number for the override alongside a valid edit
- **THEN** the request is rejected and the agent is unchanged

#### Scenario: An agent is edited during a turn

- **WHEN** the override changes after a turn has captured its agent settings
- **THEN** the save boundary associated with that turn uses the captured override
- **AND** the next turn uses the updated override

### Requirement: Operators can configure memory tools through Agent management

A supporting server SHALL advertise `agent-memory-tools` in discovery and expose `memory_tools` on Agent create, read, list, and patch through the existing authenticated Agent operations. The WebUI agent editor SHALL offer one read choice and individual add, update and delete choices when that capability is advertised and retain edit compatibility with servers that omit it.

#### Scenario: An operator enables a read-only subset

- **WHEN** the operator selects only the read permission in the agent editor and saves
- **THEN** reopening the editor shows that choice and only list, search and read are selected

#### Scenario: A legacy server omits the capability

- **WHEN** the WebUI connects to a server that omits `agent-memory-tools`
- **THEN** the editor omits those controls and sends no `memory_tools` field

### Requirement: Agents retain explicit integration selections

Agents on servers supporting integrations SHALL retain an ordered list of unique integration IDs in their durable configuration. Agent creation and updates SHALL reject unknown or duplicate IDs. Omission SHALL default to an empty list on create and preserve the current selection on update. An empty list SHALL clear the selection.

#### Scenario: An agent is migrated or created without a selection

- **WHEN** an existing agent is migrated or a client creates an agent without the new field
- **THEN** the agent has an empty integration selection and its existing behavior is preserved

#### Scenario: A selection is edited

- **WHEN** an operator changes an agent's selection and resumes an existing session for the agent
- **THEN** the next turn uses the changes and the selection survives reopening the store

#### Scenario: An agent update includes an invalid selection

- **WHEN** an update supplies an unknown or duplicate integration ID alongside another agent edit
- **THEN** the entire update is rejected and the prior agent configuration is preserved

### Requirement: Agents retain a system information tools opt-in

Each Agent SHALL persist a boolean `system_information_enabled`. Missing values on create or in older records SHALL mean false. Updates SHALL preserve the setting when omitted, accept false to disable it, and reject null and non-boolean values atomically. Existing sessions SHALL use the saved setting on their next turn.

#### Scenario: Older agents coexist with opted-in agents
- **WHEN** an operator enables the setting on one Agent and reopens the store
- **THEN** the edited Agent retains its opt-in and older unedited Agents resolve to false

#### Scenario: An Agent edit omits or clears the setting
- **WHEN** an operator edits another field and later sets the opt-in to false
- **THEN** the first edit preserves the setting and the second disables it for subsequent turns

#### Scenario: An Agent edit supplies an invalid value
- **WHEN** an operator supplies null or a non-boolean value alongside a valid name change
- **THEN** the entire edit is rejected and the prior configuration is preserved

### Requirement: Agents retain zero or one role and sparse exceptions
An agent SHALL support one optional active role by ID and independently saved overrides with or without membership. Switching or clearing the role SHALL retain every individual choice. Existing agent visibility rules SHALL remain independent of role selection.

#### Scenario: Change and remove membership
- **WHEN** an agent explicitly disables a role integration and later changes and clears its role
- **THEN** the integration stays disabled and other inherited settings follow the new parent after each operation

#### Scenario: Reject multiple roles
- **WHEN** a client supplies multiple role IDs or an unavailable role
- **THEN** the entire update fails without changing the agent

### Requirement: Upgrade by difference exactly once
Existing active and archived agents SHALL gain no role. Only settings differing from the upgrade release defaults SHALL become overrides, including explicit exclusions from enabled defaults. Migration SHALL retain ordered selections, unresolved references and context bindings. Later upgrades SHALL preserve explicit choices even when defaults match.

#### Scenario: Default-on item absent from old selection
- **WHEN** a legacy agent selected only memory read and search
- **THEN** the other three memory tools are explicitly disabled and the combined read permission inherits

#### Scenario: Restart after a later pin
- **WHEN** an operator pins an inherited value and the store reopens
- **THEN** the pin remains present and a subsequent role change cannot replace it

### Requirement: Consolidate stored read choices once

Upgrades SHALL give active and archived agents and roles the logical OR of their former effective read and search choices, preserving inheritance where neither was overridden and keeping explicit choices pinned. They SHALL remove the search key and preserve unrelated settings, ordering of unrelated items and role membership.

#### Scenario: A child differs from its parent
- **WHEN** both parent permissions are false and the agent enabled only search
- **THEN** the role denies read and the agent retains an explicit read grant after reopening

#### Scenario: Both disabled
- **WHEN** an agent previously disabled both operations
- **THEN** it keeps an explicit read denial and a subsequent restart preserves later edits
