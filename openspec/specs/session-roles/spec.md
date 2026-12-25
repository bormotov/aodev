# session-roles Specification

## Purpose

Let users extend an agent for one chat using roles from the global registry while keeping other chats independent.

## Requirements

### Requirement: User-only assignments at creation
Only the user SHALL be able to assign session roles, exclusively when creating the chat. Each agent participant’s selection SHALL default independently to empty and belong exclusively to that participant. Agent tools and change plans MUST NOT assign or mutate session roles.

#### Scenario: Isolate two chats
- **WHEN** the user selects a reviewer role in one chat and creates another with the same agent and no selection
- **THEN** only the first chat’s agent participant has the reviewer assignment and the agent remains unchanged

#### Scenario: Branch a chat
- **WHEN** the user branches a chat with session roles
- **THEN** the new branch starts with no session roles and the source keeps its assignments

#### Scenario: Attempt self-assignment
- **WHEN** an agent attempts to assign a session role through a tool or a proposed session change
- **THEN** no assignment is made and no applicable plan containing that assignment is created

#### Scenario: Repeat an agent
- **WHEN** the same agent appears twice with roles selected only for the second membership
- **THEN** the first membership has no session roles

### Requirement: Resolve the union by identity
For each acting participant, effective roles SHALL be the union of the agent's current role IDs and that participant's stored session role IDs, counting each active ID once. Missing and archived session roles SHALL be reported and ignored. Session references alone SHALL NOT block archival.

#### Scenario: Membership changes twice
- **WHEN** the agent gains a role already selected for the chat
- **THEN** the role applies once and both sources retain their references
- **WHEN** the agent subsequently loses it
- **THEN** the session assignment still applies

#### Scenario: Restore the same identity
- **WHEN** a session-only role is archived and its name reused
- **THEN** the original ID is reported as unavailable and neither role contributes through that reference
- **WHEN** the original ID becomes active again
- **THEN** the next turn uses its current contents

### Requirement: Add Skills and integrations
Session roles SHALL add explicit Skill and integration grants to the existing agent selection, subject to explicit agent exclusions. A session denial or omitted choice MUST NOT remove a grant. Session roles SHALL leave access scope, other permissions, tool switches, delegation and runtime restrictions unchanged.

#### Scenario: Combine sparse choices
- **WHEN** one session role enables a Skill and another disables it and an existing agent integration
- **THEN** the eligible Skill and existing integration are both selected

#### Scenario: Preserve an agent exception
- **WHEN** the agent explicitly disables an integration granted by a session role
- **THEN** the integration remains disabled until that agent exception is reset
