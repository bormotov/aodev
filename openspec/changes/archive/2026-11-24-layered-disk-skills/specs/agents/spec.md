# Spec Delta

## MODIFIED Requirements

### Requirement: Agents have durable identity and configuration

The domain SHALL support creating, reading, and updating agent records with an opaque ID, name, backend ID, model reference, system prompt, optional project label, optional workspace binding, and explicit Skill attachments. The ID SHALL remain stable through edits. The project label SHALL be stored without affecting resolution or execution. Skills SHALL be attachable to multiple agents, and each agent SHALL be able to reference multiple Skills. Existing managed Skill ID attachments SHALL remain valid.

#### Scenario: Agent is edited and reopened

- **WHEN** an agent's configuration is edited and the persistent store is reopened
- **THEN** reading the agent by its original ID returns the edited values, including any project label, workspace binding, and attached Skills

#### Scenario: Backend supplies the model

- **WHEN** the backend does not expose a model choice or a legacy configuration has no recorded model
- **THEN** the model reference can represent use of the backend's default

#### Scenario: Skills are attached to multiple agents

- **WHEN** one Skill is attached to more than one agent and an agent has multiple attached Skills
- **THEN** each agent retains its own set of Skill references and the Skill remains available to each referencing agent in an eligible context

## ADDED Requirements

### Requirement: Agent scope limits Skill attachment visibility

Global agents SHALL be able to attach Skills visible from any workspace or project and from the system store. Workspace-bound agents SHALL be able to attach global Skills and Skills visible in their workspace or its projects. Updates to scope or attachments SHALL reject newly out-of-scope selections.

#### Scenario: A workspace-bound agent selects a Skill

- **WHEN** one Skill is available only in a project of the agent's workspace and a different Skill is available only in another workspace
- **THEN** the first Skill can be attached and the second cannot

#### Scenario: A global agent selects Skills across workspaces

- **WHEN** a global agent attaches names available in two different workspaces
- **THEN** both attachments can be retained and each is usable only where it resolves in the session context

#### Scenario: A session context is outside the agent's workspace

- **WHEN** a workspace-bound agent is evaluated in a session context outside its bound workspace
- **THEN** it cannot advertise or load disk Skills from that context

### Requirement: Only explicitly attached Skill names are used

Each explicit attachment SHALL select a name for session resolution. Existing managed ID attachments SHALL contribute their current managed name and retain their managed reference. An unresolved name SHALL remain attached and SHALL be omitted from the effective set until it resolves.

#### Scenario: Skill availability differs by project

- **WHEN** an attached Skill exists only in one project and the same agent is used in another project
- **THEN** the attachment remains stored and is unavailable for that turn

#### Scenario: A visible Skill is unattached

- **WHEN** a valid Skill is visible in a session context and its name is unattached
- **THEN** the Skill is excluded from the effective set
