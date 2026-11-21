# Workspace Tools Delta

## MODIFIED Requirements

### Requirement: Workspace tools are enabled by local configuration

The Python CLI and regular HTTP server SHALL enable `cd`, `ls`, `grep` and `read` only when `[workspace].root` names an existing absolute directory in the effective configuration. An invalid root SHALL produce a startup configuration error for turn commands and the regular server. Both entry points SHALL advertise and execute their registered tools for client and native tool modes. Tool mode `none` SHALL receive an empty tool list.

#### Scenario: Workspace configured for a tool-capable backend

- **WHEN** the operator configures a workspace root and a turn uses a tool-capable backend
- **THEN** the model receives the four workspace tool specifications and the runtime can execute their calls

#### Scenario: Workspace omitted or tools unsupported

- **WHEN** no workspace root is configured
- **THEN** the four workspace tools are absent
- **AND** a backend with tool mode `none` can generate a reply with an empty tool list even when a workspace is configured

#### Scenario: Invalid root

- **WHEN** the configured root is relative, missing or points to a file
- **THEN** `run`, `chat` and the regular server report a configuration error before executing a turn or accepting requests

#### Scenario: Workspace root is inherited from an earlier source

- **WHEN** a config file sets an absolute workspace root and a later file changes a server option only
- **THEN** the application uses the workspace root from the earlier file
