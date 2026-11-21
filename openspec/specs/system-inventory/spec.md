# system-inventory Specification

## Purpose

Expose an inspectable summary of the running service and its sanitized startup configuration to authenticated clients.

## Requirements

### Requirement: Authenticated system inventory

The API SHALL offer an optional authenticated system inventory operation. It SHALL report the running storage type and available details, including the SQLite database path, memory implementation, configured inference backends, and all registered tools with their availability. The inventory SHALL distinguish unavailable or unknown information from an empty list.

#### Scenario: Inspect runtime components

- **WHEN** an authenticated client requests the inventory of a service using SQLite and registered tools
- **THEN** it receives the storage type and path, memory implementation, backend identities and tool names with availability

#### Scenario: Access without credentials

- **WHEN** authentication is enabled and an unauthenticated client requests the inventory
- **THEN** the server returns 401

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

### Requirement: Sensitive configuration is redacted before transmission

The service SHALL redact passwords, API keys, tokens, credentials and secrets from configuration contents before exposing them. Environment variable references SHALL remain names and SHALL never be resolved into values. If safe sanitization cannot be guaranteed, the service SHALL withhold contents and report them unavailable.

#### Scenario: Secret values and references

- **WHEN** startup configuration contains a password, an API key and an environment variable reference
- **THEN** the response masks the password and key and retains only the variable name

### Requirement: Inventory is optional and extensible

The API SHALL advertise inventory support as an additive capability. Clients SHALL tolerate additional component kinds and fields. Implementations without this capability remain compatible.

#### Scenario: Older implementation

- **WHEN** an implementation does not advertise system inventory
- **THEN** clients can continue using the existing API operations
