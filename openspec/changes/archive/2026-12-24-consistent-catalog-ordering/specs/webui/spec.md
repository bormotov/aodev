## ADDED Requirements

### Requirement: Directory views share alphabetical display order

The WebUI SHALL sort loaded entries in directories, pickers and reference lists for Skills, native and MCP integrations, agents, roles, projects, backends and models by ascending display name within each existing group. It SHALL use locale-aware, case-insensitive numeric comparison, fall back to the displayed identifier when unnamed, and break ties by stable identity. Group order and membership SHALL remain unchanged.

#### Scenario: A catalog and a picker show the same names
- **WHEN** a group receives Tool 10, apple and Tool 2 in that order
- **THEN** the English UI shows apple, Tool 2 and Tool 10 in both views

#### Scenario: Duplicate names and updates
- **WHEN** two Skills have equal names in different scopes and another entry is added or renamed
- **THEN** both namesakes remain distinguishable in stable order and the changed entry appears in its new position within its group

### Requirement: Directory ordering preserves choices

Display ordering SHALL preserve existing defaults, selected identities, retained selection sequence, bulk selection semantics and attachment precedence. It SHALL apply only to directory entries.

#### Scenario: Display order differs from saved order
- **WHEN** a user opens an Agent with integrations and Skills attached in reverse alphabetical order and edits only its name
- **THEN** the options appear alphabetically and neither attachment list is rewritten

#### Scenario: A default comes from the original list
- **WHEN** the default backend sorts after another available backend
- **THEN** the original default remains selected

### Requirement: Directory loading respects server capabilities

The WebUI SHALL request `sort=name` for supported paginated directory views when the server advertises `catalog-name-sort`. It SHALL preserve existing pagination controls and apply display ordering across all loaded entries after merging pages or sources.

#### Scenario: Older server
- **WHEN** the capability is absent and a later page contains an earlier name
- **THEN** the UI omits the sort parameter and inserts the new entry in alphabetical position

#### Scenario: Supported server
- **WHEN** a user requests the next page of a name-ordered directory
- **THEN** the request retains the name sort and applicable filters and uses the cursor from that query
