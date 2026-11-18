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

The inventory SHALL identify the configuration file selected at startup and return its sanitized startup contents. When no file was loaded, it SHALL report that built-in defaults were used. It SHALL distinguish unavailable contents from an absent file and SHALL NOT reread a changed file as if it were the startup configuration.

#### Scenario: Configuration changes after startup

- **WHEN** the loaded file is edited after the server starts
- **THEN** inventory still describes the configuration snapshot used at startup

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
