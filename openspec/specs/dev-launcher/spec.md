# dev-launcher Specification

## Purpose

Provide one-command local startup and development supervision for the application.

## Requirements

### Requirement: Launch the built application
`just up` and `aodev-devtools up` SHALL make the UI build current, start the server serving it, await API readiness, print the login URL and open it unless `--no-open` is supplied.

#### Scenario: Current build is reused
- **WHEN** the UI inputs match the build stamp and `--rebuild` is absent
- **THEN** the existing build is served without rebuilding

#### Scenario: Inputs change
- **WHEN** UI source, package metadata, lockfile or OpenAPI contract changes, or `--rebuild` is supplied
- **THEN** API types are regenerated and the UI is built before the server starts

#### Scenario: Dependencies need installation
- **WHEN** node_modules is missing or the lockfile changed
- **THEN** dependencies are installed using the frozen lockfile before rebuilding

### Requirement: Launch development services
`just dev` and `aodev-devtools dev` SHALL start the API and Vite with the API proxy configured, await both services, print the Vite login URL and open it unless `--no-open` is supplied.

#### Scenario: Both services become ready
- **WHEN** the API responds and Vite listens
- **THEN** the launcher presents the Vite URL

### Requirement: Supervise child processes
The launcher SHALL prefix child output by process, use terminal-aware color, bound readiness waits, and stop all children on SIGINT, SIGTERM or unexpected child exit, escalating to kill after a timeout. Unexpected exit or startup failure SHALL produce a nonzero status and leave no children behind.

#### Scenario: A child crashes
- **WHEN** one child exits unexpectedly
- **THEN** the other children are stopped and the launcher exits nonzero

#### Scenario: Port is busy
- **WHEN** a requested port cannot be bound
- **THEN** the launcher reports the busy port and the option to change it

### Requirement: Launcher options

Both launchers SHALL accept `--no-open`, `--port`, repeatable `--config PATH`, `--db` and server arguments after `--`. The `up` launcher SHALL also accept `--rebuild`. Linux and macOS SHALL be supported.

#### Scenario: Server arguments are forwarded

- **WHEN** arguments follow `--`
- **THEN** they are passed to `aodev serve`

#### Scenario: Explicit config file order is preserved

- **WHEN** a launcher is given multiple `--config` paths
- **THEN** it forwards them to `aodev serve` in the same order

### Requirement: Unexpected child exits include their diagnostic output
When a child exits before the launcher is ready, the launcher error SHALL include the child's recent output needed to explain the failure, without requiring the operator to locate earlier prefixed lines.

#### Scenario: API rejects stale workspace configuration
- **WHEN** the API exits during startup because its configured workspace directory is missing
- **THEN** the launcher reports the API exit and includes the workspace configuration error with its configured path and recovery guidance

#### Scenario: Child exits without diagnostic output
- **WHEN** a child exits before readiness without writing diagnostic output
- **THEN** the launcher reports which child exited and its exit status without referring to earlier output
