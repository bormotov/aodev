# Development Launcher Delta

## MODIFIED Requirements

### Requirement: Launcher options

Both launchers SHALL accept `--no-open`, `--port`, repeatable `--config PATH`, `--db` and server arguments after `--`. The `up` launcher SHALL also accept `--rebuild`. Linux and macOS SHALL be supported.

#### Scenario: Server arguments are forwarded

- **WHEN** arguments follow `--`
- **THEN** they are passed to `aodev serve`

#### Scenario: Explicit config file order is preserved

- **WHEN** a launcher is given multiple `--config` paths
- **THEN** it forwards them to `aodev serve` in the same order
