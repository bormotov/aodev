# Spec Delta

## ADDED Requirements

### Requirement: Agents retain explicit memory tool selections

Each agent SHALL persist an independently selectable subset of `memory_search`, `memory_read`, `memory_add`, `memory_update`, and `memory_delete`. A missing selection on create or in older records SHALL mean an empty set. Omission on update SHALL preserve the selection and an empty array SHALL clear it. Unknown or duplicate names and null SHALL be rejected atomically.

#### Scenario: Agents have different permissions in the same project

- **WHEN** one agent has search and read selected and another agent has all five tools selected
- **THEN** the first agent can only search and read through memory tools while the second can also mutate memory

#### Scenario: A selection survives reopening

- **WHEN** an operator saves a selection and reopens the store
- **THEN** agent reads return the saved selection and a resumed session uses it on its next turn

### Requirement: Operators can configure memory tools through Agent management

A supporting server SHALL advertise `agent-memory-tools` in discovery and expose `memory_tools` on Agent create, read, list, and patch through the existing authenticated Agent operations. The WebUI agent editor SHALL offer individual choices when that capability is advertised and retain edit compatibility with servers that omit it.

#### Scenario: An operator enables a read-only subset

- **WHEN** the operator selects the search and read tools in the agent editor and saves
- **THEN** reopening the editor shows those choices and only those memory tools are selected

#### Scenario: A legacy server omits the capability

- **WHEN** the WebUI connects to a server that omits `agent-memory-tools`
- **THEN** the editor omits those controls and sends no `memory_tools` field
