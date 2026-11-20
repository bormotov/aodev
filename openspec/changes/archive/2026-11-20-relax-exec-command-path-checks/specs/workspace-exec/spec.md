# Spec Delta

## MODIFIED Requirements

### Requirement: Exec launches one program in the workspace
The tool SHALL accept a required `command` string and an optional `cwd` string. It SHALL split the command using POSIX quoting and launch the resulting program and arguments directly, without validating executable or argument paths against the workspace. Shell expansion and implicit shell interpretation SHALL be disabled. The default startup directory SHALL be `workspace.root`. Explicit `cwd` SHALL be relative to that root and name an existing directory within it.

#### Scenario: Default after cd
- **WHEN** an agent changes the turn directory using `cd` and then calls `exec` without `cwd`
- **THEN** the program starts in the configured workspace root
- **AND** later file tools still use the turn directory set by `cd`

#### Scenario: Explicit working directory
- **WHEN** the agent passes `cwd = "subdir"` and it names a directory inside the workspace
- **THEN** the program starts there and a later call without `cwd` starts at the root

#### Scenario: Command paths outside the workspace
- **WHEN** the command names an executable or argument path outside the workspace
- **THEN** `exec` passes that path to the program without workspace path validation
- **AND** the program's access remains governed by the service account's operating-system permissions

#### Scenario: Invalid working directory or input
- **WHEN** the call has invalid arguments or the working directory is absolute, missing, a file, above the root, or contains a symlink component
- **THEN** the tool reports an error without starting a program
