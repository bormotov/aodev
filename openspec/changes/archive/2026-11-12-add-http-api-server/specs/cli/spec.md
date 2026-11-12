# Spec Delta

## ADDED Requirements

### Requirement: `aodev serve` starts the HTTP API server
`aodev serve` SHALL start the HTTP server and serve until interrupted. It SHALL accept `--host`, `--port`, `--config`, `--db`, `--log-file`, `--log-level`, `--verbose` and `--conformance`. Values not supplied as options MUST resolve through the environment, the configuration file and the documented defaults, in that order. Invalid configuration, an unusable database or an unsafe bind MUST exit with code 2 before the server accepts requests.

#### Scenario: Server starts and answers
- **WHEN** `aodev serve` starts successfully
- **THEN** the API answers `getInfo` on the bound address
- **AND** the command runs until interrupted

#### Scenario: Option overrides the file
- **WHEN** `--port` is supplied and the file configures another port
- **THEN** the server binds the option's port

#### Scenario: Configuration failure exits 2
- **WHEN** the selected configuration file is invalid
- **THEN** the command exits with code 2
- **AND** no socket is bound

### Requirement: The server shares composition with the CLI
`aodev serve` SHALL use the same backend configuration, session store, tool registry, clock and identifier generation as `aodev run` and `aodev chat`, so a database written by one command is readable by the other.

#### Scenario: Shared database
- **WHEN** a session is created through the server and the database is inspected with `aodev sessions show`
- **THEN** the same session and its messages are returned

#### Scenario: Same backend configuration
- **WHEN** the configuration declares a backend and both the CLI and the server use it
- **THEN** both resolve the same backend identifier and kind

### Requirement: Conformance mode is self-contained
`aodev serve --conformance` SHALL use a temporary database, expose the contract's `conformance` backend, and refuse a non-loopback bind. It MUST leave no database file behind when it stops.

#### Scenario: Conformance mode starts
- **WHEN** `aodev serve --conformance` starts on loopback
- **THEN** the `conformance` backend is listed and usable
- **AND** no persistent database file is left after shutdown

#### Scenario: Conformance mode refuses a public bind
- **WHEN** `aodev serve --conformance` is asked to bind a non-loopback address
- **THEN** the command exits with code 2
- **AND** no socket is bound
