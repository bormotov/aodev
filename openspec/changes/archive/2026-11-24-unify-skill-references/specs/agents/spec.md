# Spec Delta

## MODIFIED Requirements

### Requirement: Agent scope limits Skill attachment visibility

Global agents SHALL be able to attach Skills visible from any workspace or project and from the system store. Workspace-bound agents SHALL be able to attach global Skills and Skills visible in their workspace or its projects. Updates to scope or attachments SHALL reject newly out-of-scope selections. A scope change SHALL reject retained scoped references outside the resulting agent scope.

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

### Requirement: Only explicitly attached Skill names are used

An agent SHALL retain one ordered list of Skill references. Each qualified reference SHALL select a definition by name and scope. Existing bare-name and managed-ID attachments SHALL retain their name-based lookup behavior. The managed-ID form SHALL continue to track the managed record's current name. An unresolved stored attachment SHALL remain attached and SHALL be omitted from the effective set until it resolves.

#### Scenario: Skill availability differs by project

- **WHEN** a reference selects a Skill in one project and the same agent is used in another project
- **THEN** the reference remains stored and is unavailable for that turn

#### Scenario: A visible Skill is unattached

- **WHEN** a valid Skill is visible and no qualified or compatible legacy attachment selects it
- **THEN** the Skill is excluded from the effective set

#### Scenario: Existing attachments survive migration

- **WHEN** persisted agents with managed-ID and bare-name attachments are migrated
- **THEN** their effective Skill order and name-based overrides are preserved, including for unresolved names that may resolve later
- **AND** a managed-ID attachment continues to follow the managed record's current name
