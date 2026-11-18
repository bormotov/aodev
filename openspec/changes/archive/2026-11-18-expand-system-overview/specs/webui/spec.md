# Spec Delta

## ADDED Requirements

### Requirement: System displays service inventory

System SHALL display the startup configuration filename and sanitized contents, or an explicit defaults or unavailable state. It SHALL display the inventory of components supplied by the API, including storage type and details, memory and tools with availability. The configuration content SHALL render as text. Existing API capabilities SHALL remain visible.

#### Scenario: Running service with configuration and tools

- **WHEN** the authenticated inventory includes a configuration file, SQLite storage and available and unavailable tools
- **THEN** System shows the file name and sanitized text, storage path, and each tool with its availability

#### Scenario: Inventory unsupported

- **WHEN** a compatible server does not support inventory
- **THEN** System shows the existing information and indicates inventory is unavailable

### Requirement: System presents backends compactly

System SHALL show configured backends in compact rows with their identifier, kind and available model, a link to backend details, and an accessible readiness check with status and detail. Rows SHALL remain usable at narrow widths and in both themes.

#### Scenario: Inspect and check a backend

- **WHEN** a user views a backend row and runs its readiness check
- **THEN** the row shows the result and the detail link remains available
