# Spec Delta

## ADDED Requirements

### Requirement: Configured path errors identify the path and required access
The application SHALL report filesystem path failures with the configured path, the access that failed, and a concrete recovery step. Optional Skill catalog roots SHALL remain skippable, but their logs SHALL include the root and filesystem reason.

#### Scenario: Database path cannot be written
- **WHEN** the configured database file or its parent directory is not writable by the service account
- **THEN** startup reports the configured database path and instructs the operator to check its file and parent-directory permissions

#### Scenario: Log path cannot be written
- **WHEN** the configured log file or its parent directory cannot be created or written
- **THEN** startup reports the configured log path and required write access on the console

#### Scenario: Web directory cannot be read
- **WHEN** the configured WebUI directory is missing or cannot be read
- **THEN** startup reports the configured path and required directory access

#### Scenario: Optional Skill root is unavailable
- **WHEN** an optional configured Skill catalog root is missing or inaccessible
- **THEN** the server logs the root path and filesystem reason and continues without Skills from that root
