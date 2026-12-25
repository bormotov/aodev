# Spec Delta

## MODIFIED Requirements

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
