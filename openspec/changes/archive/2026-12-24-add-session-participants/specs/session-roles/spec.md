# Spec Delta

## MODIFIED Requirements

### Requirement: User-only assignments at creation
Only the user SHALL be able to assign session roles, exclusively when creating the chat. The selection SHALL default to empty and belong exclusively to the new session’s agent participant. Agent tools and change plans MUST NOT assign or mutate session roles.

#### Scenario: Isolate two chats
- **WHEN** the user selects a reviewer role in one chat and creates another with the same agent and no selection
- **THEN** only the first chat’s agent participant has the reviewer assignment and the agent remains unchanged

#### Scenario: Branch a chat
- **WHEN** the user branches a chat with session roles
- **THEN** the new branch starts with no session roles and the source keeps its assignments

#### Scenario: Attempt self-assignment
- **WHEN** an agent attempts to assign a session role through a tool or a proposed session change
- **THEN** no assignment is made and no applicable plan containing that assignment is created

