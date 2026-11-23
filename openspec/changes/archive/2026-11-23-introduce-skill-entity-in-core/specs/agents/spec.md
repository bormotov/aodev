# Spec Delta

## MODIFIED Requirements

### Requirement: Agents have durable identity and configuration

The domain SHALL support creating, reading, and updating agent records with an opaque ID, name, backend ID, model reference, system prompt, optional project label, and a set of attached skill IDs. The ID SHALL remain stable through edits. The project label SHALL be stored without affecting resolution or execution. Skills SHALL be attachable to multiple agents, and each agent SHALL be able to reference multiple skills.

#### Scenario: Agent is edited and reopened

- **WHEN** an agent's configuration is edited and the persistent store is reopened
- **THEN** reading the agent by its original ID returns the edited values, including any project label and attached skills

#### Scenario: Backend supplies the model

- **WHEN** the backend does not expose a model choice or a legacy configuration has no recorded model
- **THEN** the model reference can represent use of the backend's default

#### Scenario: Skills are attached to multiple agents

- **WHEN** one skill is attached to more than one agent and an agent has multiple attached skills
- **THEN** each agent retains its own set of skill references and the skill remains available to each referencing agent

