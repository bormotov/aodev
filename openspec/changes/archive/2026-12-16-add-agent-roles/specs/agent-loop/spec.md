# Spec Delta

## ADDED Requirements

### Requirement: Each turn captures effective role settings
Each turn, including a resumed session, SHALL resolve current defaults, role and agent choices once before assembling tools and Skills. Runtime restrictions including backend support, server configuration, integration readiness and resource context SHALL still apply. A configured permission SHALL NOT enable a disabled runtime capability.

#### Scenario: Change a role mid-turn
- **WHEN** an operator removes an inherited permission during a running turn
- **THEN** that turn retains its captured configuration and the next turn in the same session uses the new one

#### Scenario: Use a project Skill from a global role
- **WHEN** the role references a qualified Skill in project A and a session runs in project B
- **THEN** that reference remains configured but cannot advertise or load A's Skill in B

#### Scenario: Server disables execution
- **WHEN** the agent explicitly enables execution while the server disables it
- **THEN** the saved selection stays on and execution tools remain unavailable
