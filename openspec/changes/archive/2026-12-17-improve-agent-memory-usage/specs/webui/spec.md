# Spec Delta

## MODIFIED Requirements

### Requirement: New agents enable capability-gated tool defaults

When the server advertises `agent-memory-tools`, the Agent create form SHALL select the four memory permissions by default unless overridden by an inherited role. When it advertises `agent-system-information`, the create form SHALL enable system information tools by default. The editor SHALL submit the corresponding versioned fields, preserving inheritance through sparse overrides. Edit forms SHALL initialize from the saved values instead.

#### Scenario: Create with memory tool defaults

- **WHEN** the user opens a new agent draft without a role on a server advertising memory tools
- **THEN** read, add, update and delete are selected and the saved effective settings reflect them
- **AND** the user can deselect any of them before saving

#### Scenario: Create with system information defaults

- **WHEN** the user opens a new agent draft on a server advertising system information tools
- **THEN** the system information opt-in is enabled and the create request includes it

#### Scenario: Edit keeps saved tool choices

- **WHEN** the user opens an existing agent
- **THEN** memory permissions and the system information opt-in use the saved values rather than create defaults

#### Scenario: Existing controls follow the consolidated permission
- **WHEN** the operator saves an agent or role through the existing editors
- **THEN** one read choice controls listing, search and direct reading and the request sends neither search nor list permission keys
