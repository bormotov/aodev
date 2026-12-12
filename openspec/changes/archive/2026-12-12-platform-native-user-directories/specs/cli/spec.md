# Spec Delta

## ADDED Requirements

### Requirement: Runnable commands share platform path resolution

Every product command that reads configuration or persistent state SHALL use the shared platform-aware directory resolver. This includes `run`, `chat`, `serve`, backend and session commands, token and database commands, and packaged or development launchers that start the server.

#### Scenario: CLI and server share defaults
- **WHEN** a CLI command and the server run for the same user without path overrides
- **THEN** they read the same managed configuration and persistent databases

#### Scenario: Launcher uses user defaults
- **WHEN** a launcher starts the server without a data path override
- **THEN** the server uses the same platform directories as a direct `aodev serve` invocation

