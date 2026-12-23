# Spec Delta

## MODIFIED Requirements

### Requirement: Each turn captures effective role settings
Each turn, including a resumed session, SHALL resolve current defaults, agent role, agent choices and active session role grants once before assembling tools and Skills. Runtime restrictions including backend support, server configuration, integration readiness and resource context SHALL still apply. A configured permission SHALL NOT enable a disabled runtime capability.

#### Scenario: Change a role mid-turn
- **WHEN** an operator removes an inherited permission during a running turn
- **THEN** that turn retains its captured configuration and the next turn in the same session uses the new one

#### Scenario: Use a project Skill from a global role
- **WHEN** the role references a qualified Skill in project A and a session runs in project B
- **THEN** that reference remains configured but cannot advertise or load A's Skill in B

#### Scenario: Server disables execution
- **WHEN** the agent explicitly enables execution while the server disables it
- **THEN** the saved selection stays on and execution tools remain unavailable

#### Scenario: Edit a session role during execution
- **WHEN** a session role gains an eligible integration and loses its only Skill grant during a turn
- **THEN** the turn keeps its captured tools and Skills through continuation
- **AND** the next turn uses the revised integration and Skill selections

#### Scenario: Share an integration
- **WHEN** two roles grant the same ready integration
- **THEN** its eligible tools are registered once using the same checks as an agent role

## ADDED Requirements

### Requirement: Explain session instruction precedence
For active session roles the assembled model prompt SHALL identify eligible Skills contributed by session roles and explicitly state that session-role instructions take precedence over conflicting agent-role instructions. This rule MUST NOT change system constraints or grant capabilities. No semantic conflict detection is required.

#### Scenario: Distinguish instruction sources
- **WHEN** an agent role contributes a writing guide and a session role contributes a review guide
- **THEN** the prompt identifies the review guide as a session contribution and tells the model to prefer its instructions in a conflict with the writing guide

#### Scenario: No active session roles
- **WHEN** all session references are unavailable or the list is empty
- **THEN** no session instruction or extra tool is introduced
