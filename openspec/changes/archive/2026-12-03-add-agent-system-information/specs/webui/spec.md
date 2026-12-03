# Agent System Information Setting

## ADDED Requirements

### Requirement: Agent forms offer the system information tools setting

The Agent create and edit forms SHALL offer a labeled system information tools toggle when the connected server advertises `agent-system-information`. The control SHALL describe the tools as read-only and scoped to the chat, default to off on creation, and reflect the saved value on edit. On unsupported servers the forms SHALL omit the control and field.

#### Scenario: An operator opts an Agent in and out
- **WHEN** a supporting server is connected and the operator saves an Agent with the toggle enabled, reopens it, and saves it disabled
- **THEN** the reopened form first shows the saved enabled state and the final save disables it

#### Scenario: An operator edits an Agent on an older server
- **WHEN** the connected server lacks the capability
- **THEN** the form omits the toggle and submits its other Agent fields as usual
