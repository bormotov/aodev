# multi-agent-chats Specification

## Purpose

Let a user compare named participants in a shared chat while keeping their effective settings independent.

## Requirements

### Requirement: Distinguishable participants
Agent display names SHALL be fixed at creation, nonblank and distinct within a chat after trimming and case folding. Repeated references to an eligible agent SHALL be supported.

#### Scenario: Two perspectives
- **WHEN** a user adds one agent as Reviewer and Author with different session roles
- **THEN** both names remain distinguishable after the agent is renamed and the chat reopens

#### Scenario: Colliding names
- **WHEN** names are "Reviewer" and " reviewer "
- **THEN** creation fails without saving a chat

### Requirement: Independent execution settings
Each participant SHALL resolve its agent's current settings with only its own session roles at turn start. Sharing an agent MUST NOT transfer session grants, approvals or private context between participants.

#### Scenario: Separate grants
- **WHEN** only Reviewer has a session role granting a Skill otherwise unavailable to the shared agent
- **THEN** Reviewer can use the Skill and Author cannot
