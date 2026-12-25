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

### Requirement: Mentionable group names
New groups SHALL require each trimmed display name to start with a Unicode letter or decimal digit and contain only letters, decimal digits, combining marks, underscores and hyphens within the existing length limit. Names SHALL exclude user and all after case folding. Existing uniqueness rules apply.

#### Scenario: Invalid member
- **WHEN** any name is "Lead Reviewer", " User " or "ALL" during group creation
- **THEN** creation fails atomically

#### Scenario: International names
- **WHEN** eligible agents use "Аня" and "Dev_2-B"
- **THEN** both names can be used directly after @

### Requirement: Group eligibility
On supporting servers mentions_enabled SHALL be derived as true for groups of two or more agents when every name satisfies the mention rules. It SHALL be false otherwise. Group rules apply to every group; mention syntax applies only when mentions_enabled is true. Incompatible groups and single-agent sessions SHALL retain prior selection and presentation without renaming participants or interpreting mentions.

#### Scenario: Reopen an incompatible chat
- **WHEN** a group contains "Lead Reviewer" and "Jo"
- **THEN** even @Jo remains plain text and the ordinary selection applies

#### Scenario: Reopen a compatible chat
- **WHEN** a pre-upgrade group contains only Sam and Jo
- **THEN** the next mention-enabled send can address either without recreating the chat
