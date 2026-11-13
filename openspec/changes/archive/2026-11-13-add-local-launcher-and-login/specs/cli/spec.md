# Spec Delta

## MODIFIED Requirements

### Requirement: Conformance mode is self-contained
`aodev serve --conformance` SHALL use a temporary database, expose the contract's `conformance` backend, disable authentication, and refuse a non-loopback bind. It MUST leave no database file behind when it stops.

#### Scenario: Conformance mode starts
- **WHEN** `aodev serve --conformance` starts on loopback
- **THEN** the `conformance` backend is listed and usable without credentials
- **AND** no persistent database file is left after shutdown

#### Scenario: Conformance mode refuses a public bind
- **WHEN** `aodev serve --conformance` is asked to bind a non-loopback address
- **THEN** the command exits with code 2
- **AND** no socket is bound

## ADDED Requirements

### Requirement: Token management
`aodev token` SHALL print the effective token to stdout; `--url` SHALL print its login URL and `--rotate` SHALL replace the persistent local token. Configuration and database selection SHALL match the server. Rotation of an environment-provided token SHALL fail with guidance to update that environment variable.

#### Scenario: Rotate local credential
- **WHEN** `aodev token --rotate` is run for a local token
- **THEN** a new token replaces the old one and is printed

### Requirement: Login URL on server startup
The server SHALL print a login URL containing the token in a URL fragment on startup and `aodev serve --open` SHALL open it in the browser. When authentication is disabled the URL SHALL contain no token.

#### Scenario: Open login URL
- **WHEN** `aodev serve --open` starts successfully
- **THEN** the browser opens the printed login URL
