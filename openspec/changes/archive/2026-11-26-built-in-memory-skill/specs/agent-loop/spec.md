# Spec Delta

## ADDED Requirements

### Requirement: Ordinary turns offer built-in memory guidance on demand

A regular CLI or server turn with at least one callable memory tool SHALL automatically include the resolved built-in `using-memory` Skill, when available, in the effective Skill set. A same-name Skill already effective through an attachment or integration SHALL take precedence. The catalog and on-demand loader SHALL use the same effective definition.

#### Scenario: Clean install and upgrade use the same rule

- **WHEN** a new agent or an agent reopened after upgrade runs a regular turn with selected memory tools and the bundled guide available
- **THEN** the model receives the built-in guide's name and situation-based description and can load its body through the existing loader
- **AND** the initial prompt omits the body

#### Scenario: A memory tool is selected but unavailable

- **WHEN** a turn has no callable memory tool, including conformance, ephemeral CLI, and backends without tool support
- **THEN** the turn does not contribute the guide automatically

#### Scenario: An operator changes the effective built-in roots

- **WHEN** the configured built-in roots contain no valid definition for the guide
- **THEN** the turn has no automatic guide and continues with its available tools

#### Scenario: A same-name Skill is already effective

- **WHEN** the turn already has an effective `using-memory` Skill
- **THEN** the catalog and loader retain that definition once, in its existing position
