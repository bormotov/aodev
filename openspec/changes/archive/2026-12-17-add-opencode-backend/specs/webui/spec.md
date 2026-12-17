# Spec Delta

## MODIFIED Requirements

### Requirement: The Backends tab adds backends of any kind

With managed editing available, the Backends tab SHALL offer an Add action on the list that stages a new backend in one revision-checked write: an unused id, a kind, and that kind's settings. The openrouter kind SHALL be offered only when the server advertises `openrouter-backend`; the opencode kind SHALL be offered only when the server advertises `opencode-backend`. Validation, conflict and read-only outcomes SHALL use the existing managed editing flows.

#### Scenario: Add a backend

- **WHEN** the operator supplies an unused id, a kind and that kind's settings and confirms
- **THEN** System stages one backend entry with the current managed revision
- **AND** the new backend appears in the list with its pending settings and the restart notice
- **AND** after restart the backend appears in the running backend list

#### Scenario: A credential kind needs a key

- **WHEN** the chosen kind is reflection, openrouter or opencode
- **THEN** the form collects a write-only direct API key or an environment variable reference and stages it with the rest of the entry

#### Scenario: An existing backend uses the proposed id

- **WHEN** the proposed id is used by a running or pending backend
- **THEN** System requires a different id and preserves the existing entry

#### Scenario: The settings are invalid

- **WHEN** the server rejects the submission
- **THEN** the form keeps the entered values and reports the problem beside the offending field

#### Scenario: The connected server does not support OpenRouter

- **WHEN** the server does not advertise `openrouter-backend`
- **THEN** the kind picker omits the openrouter kind

#### Scenario: The connected server does not support OpenCode

- **WHEN** the server does not advertise `opencode-backend`
- **THEN** the kind picker omits the opencode kind
