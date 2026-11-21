# HTTP API Server Delta

## MODIFIED Requirements

### Requirement: Server settings follow options, environment, file, default

Server settings SHALL use the managed configuration source order, reading persisted options from the `[server]` table of the managed and explicit TOML sources. Settings SHALL include bind address, port, token variable name, origins, event retention, retained-turn cap, per-turn event cap, request size limit, cancellation wait and shutdown grace.

#### Scenario: Option wins

- **WHEN** an option is set by the managed file, an explicit file, the environment, and a CLI option
- **THEN** the CLI option value is used

#### Scenario: Defaults are bounded

- **WHEN** no server settings are supplied
- **THEN** the server binds loopback, retains terminal events for at least five minutes and caps event volume
