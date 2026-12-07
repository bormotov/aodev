# Spec Delta

## ADDED Requirements

### Requirement: Tool calls carry an optional display label

A `ToolCall` in an assistant message and the `tool_call` payload of `tool.called` SHALL accept an
optional nonempty string `label`. The label is harness-resolved display metadata for the call
target, such as a Skill name. It MUST NOT replace `arguments` or be sent to an inference backend
as model or tool input. Clients MUST treat an absent label as unlabeled.

#### Scenario: A labeled call streams and persists

- **WHEN** a server advertising `tool-call-labels` runs a turn whose tool call resolves a label
- **THEN** `tool.called` carries the label
- **AND** the linked assistant message carries the same label on that tool call
- **AND** reading the session history returns the persisted label

#### Scenario: An unlabeled call keeps the existing shape

- **WHEN** a tool call resolves no label
- **THEN** the tool call omits `label` and its id, name, and arguments are unchanged

#### Scenario: Replaying a labeled call omits the label from inference input

- **WHEN** history containing a labeled tool call is projected into a model request
- **THEN** the backend receives only the call id, name, and arguments from that call

### Requirement: Older load_skill calls resolve their name on read

When serving message history, a server advertising `tool-call-labels` SHALL resolve an unlabeled
`load_skill` call from the session's current Skill context and include the resolved name as
`label`. It MUST NOT rewrite the stored message or change the call arguments. If the Skill cannot
be resolved, the call remains unlabeled.

#### Scenario: An older load_skill call names its Skill

- **WHEN** a stored `load_skill` call has no label and its Skill ID resolves in the current session context
- **THEN** the message response includes the Skill name as the call label
- **AND** the stored message remains unchanged

#### Scenario: An older load_skill target is unavailable

- **WHEN** a stored `load_skill` call has no label and its Skill ID no longer resolves
- **THEN** the response omits the label and keeps the original arguments

### Requirement: The tool-call-labels capability reports label support

`getInfo` SHALL include `tool-call-labels` when the implementation can attach and persist
tool-call labels. The capability is additive; implementations without it keep the existing
tool-call shape.

#### Scenario: A supporting server advertises the capability

- **WHEN** a client reads `getInfo` from a server that supports tool-call labels
- **THEN** `tool-call-labels` appears in `capabilities`

#### Scenario: An older server omits the capability

- **WHEN** a server does not advertise `tool-call-labels`
- **THEN** clients do not require the `label` field and continue to render unlabeled calls
