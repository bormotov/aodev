# workspace-exec Specification

## Purpose

Let an operator enable local program execution for agents and control where each program starts.

## Requirements

### Requirement: Program execution requires explicit configuration

The Python CLI and regular HTTP server SHALL register `exec` only when `[workspace].exec_enabled = true` and a valid `[workspace].root` is configured. The flag SHALL default to false. Enabling it without a valid root SHALL fail startup. Client and native tool modes SHALL receive the enabled tool. Mode `none` and the conformance profile SHALL omit it.

#### Scenario: Workspace enabled for inspection only

- **WHEN** the operator sets a root and omits `exec_enabled`
- **THEN** the agent registry does not contain `exec`

#### Scenario: Operator enables execution

- **WHEN** execution is enabled with a valid root and the backend supports tools
- **THEN** the model receives the `exec` specification and can call it

### Requirement: Exec launches one program in the workspace

The tool SHALL accept a required `command` string and an optional `cwd` string. It SHALL split the command using POSIX quoting and launch the resulting program and arguments directly, without validating executable or argument paths against the workspace. Shell expansion and implicit shell interpretation SHALL be disabled. The default startup directory SHALL be the turn's current working directory. A nonempty explicit `cwd` SHALL identify an existing directory within the workspace, either as a path relative to the workspace root or as an absolute path. Absolute paths outside the workspace SHALL be rejected. Both forms SHALL reject paths that escape the workspace or contain a symlink component. The tool description SHALL instruct agents to select the startup directory with `cwd` or rely on the turn's current directory, and SHALL state that `command` is one program and its arguments, not a shell command or chain; agents SHALL NOT prefix it with `cd` or shell operators such as `&&`.

#### Scenario: Default before navigation

- **WHEN** the agent calls `exec` without `cwd` or supplies an empty string before calling `cd`
- **THEN** the program starts in the session's eligible project directory, or at the workspace root if the turn started there

#### Scenario: Default after cd

- **WHEN** an agent changes the turn directory using `cd` and then calls `exec` without `cwd`
- **THEN** the program starts in the directory selected by `cd`
- **AND** later workspace tools still use that directory

#### Scenario: Explicit working directory

- **WHEN** the agent passes `cwd = "subdir"` and it names a directory inside the workspace
- **THEN** the program starts there and a later call without `cwd` starts in the turn's current directory

#### Scenario: Absolute working directory inside workspace

- **WHEN** the agent passes an absolute `cwd` that names an existing directory inside the workspace without traversing a symlink
- **THEN** the program starts in that directory
- **AND** a later call without `cwd` starts in the turn's current directory

#### Scenario: Agent selects a directory without shell composition

- **WHEN** the agent needs a program to start in a directory other than the turn's current directory
- **THEN** the agent passes that workspace-relative directory through `cwd` or first changes the turn directory with `cd`
- **AND** the `command` contains only the program and its arguments without a `cd` prefix or shell operator

#### Scenario: Command paths outside the workspace

- **WHEN** the command names an executable or argument path outside the workspace
- **THEN** `exec` passes that path to the program without workspace path validation
- **AND** the program's access remains governed by the service account's operating-system permissions

#### Scenario: Invalid working directory or input

- **WHEN** the call has invalid arguments or the working directory is missing, a file, outside the root, or contains a symlink component
- **THEN** the tool reports an error without starting a program

#### Scenario: Absolute explicit working directory

- **WHEN** the agent supplies an absolute `cwd` outside the workspace
- **THEN** the tool reports an error without starting a program

#### Scenario: Shell-style command chain is not interpreted

- **WHEN** the agent supplies `cd <directory> && command` as the `command` value
- **THEN** the tool does not interpret it as a shell command chain
- **AND** the agent-facing description directs the agent to pass the directory with `cwd` and the program separately

### Requirement: Exec returns the program outcome

The tool SHALL return stdout, stderr, exit status and truncation indicators through the existing text result linked to the call ID. A nonzero exit SHALL remain a tool result. Signal termination SHALL be identifiable. A malformed command or launch failure SHALL use the existing tool error behavior for the active mode.

#### Scenario: Program returns a nonzero status

- **WHEN** the program writes to both output streams and exits with status 2
- **THEN** the agent receives both streams and status 2 and can continue the turn

### Requirement: Exec bounds process runtime and output

The tool SHALL provide no interactive input, enforce a 30-second execution deadline and limit serialized result text to 32 KiB with explicit truncation indicators. On timeout or turn cancellation it SHALL stop the launched process group and reap the child. Timeout SHALL be reported to the agent, and turn cancellation SHALL propagate through the existing turn lifecycle.

#### Scenario: Oversized output

- **WHEN** a program generates more output than fits in the result
- **THEN** the response identifies the truncated streams and stays within 32 KiB

#### Scenario: Timed out or cancelled program

- **WHEN** a running process exceeds the deadline or the user cancels the turn
- **THEN** the execution stops and the child is reaped
