# Spec Delta

## MODIFIED Requirements

### Requirement: Exec launches one program in the workspace

The tool SHALL accept a required `command` string and an optional `cwd` string. It SHALL split the command using POSIX quoting and launch the resulting program and arguments directly, without validating executable or argument paths against the workspace. Shell expansion and implicit shell interpretation SHALL be disabled. The default startup directory SHALL be the turn's current working directory. A nonempty explicit `cwd` SHALL be relative to the workspace root and name an existing directory within it.

#### Scenario: Default before navigation

- **WHEN** the agent calls `exec` without `cwd` or supplies an empty string before calling `cd`
- **THEN** the program starts in the session's eligible project directory, or at the workspace root if the turn started there

#### Scenario: Default after cd

- **WHEN** an agent changes the turn directory using `cd` and then calls `exec` without `cwd`
- **THEN** the program starts in the directory selected by `cd`
- **AND** later workspace tools still use that directory

#### Scenario: Explicit working directory

- **WHEN** the agent passes `cwd = "subdir"` and it names a directory relative to the workspace root
- **THEN** the program starts there and a later call without `cwd` starts in the turn's current directory

#### Scenario: Command paths outside the workspace

- **WHEN** the command names an executable or argument path outside the workspace
- **THEN** `exec` passes that path to the program without workspace path validation
- **AND** the program's access remains governed by the service account's operating-system permissions

#### Scenario: Invalid working directory or input

- **WHEN** the call has invalid arguments or the startup directory is missing, a file, outside the root, or contains a symlink component
- **THEN** the tool reports an error without starting a program

#### Scenario: Absolute explicit working directory

- **WHEN** the agent supplies an absolute `cwd`
- **THEN** the tool reports an error without starting a program
