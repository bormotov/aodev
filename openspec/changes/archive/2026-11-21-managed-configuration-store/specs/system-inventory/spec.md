# System Inventory Delta

## MODIFIED Requirements

### Requirement: Startup configuration snapshot

The existing inventory snapshot SHALL identify the highest-priority file actually read at startup and return its sanitized contents as read. With no file input, it SHALL report built-in defaults. It SHALL distinguish unavailable contents from an absent file and serve the captured snapshot for the life of the process.

#### Scenario: Configuration changes after startup

- **WHEN** a file read at startup is edited or rewritten after it was read
- **THEN** inventory still describes the captured startup file snapshot

#### Scenario: More than one file is read

- **WHEN** the managed file and two explicit files are read
- **THEN** the existing snapshot identifies the second explicit file and returns its sanitized startup contents

#### Scenario: First startup creates a managed file

- **WHEN** no file was read but startup creates a managed file
- **THEN** the existing snapshot still reports built-in defaults
