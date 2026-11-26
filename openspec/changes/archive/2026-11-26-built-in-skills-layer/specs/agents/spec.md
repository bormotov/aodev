# Spec Delta

## MODIFIED Requirements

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
- **THEN** it cannot advertise or load workspace or project Skills from that context

#### Scenario: Scope changes with attachments

- **WHEN** the agent moves to a different workspace and its proposed attachment list still includes a reference to the previous workspace
- **THEN** the scope and attachment changes are rejected together

#### Scenario: An agent changes workspace scope with a built-in attachment

- **WHEN** a valid scope change retains a qualified built-in reference
- **THEN** the reference stays attached and retains its built-in origin in the new scope
