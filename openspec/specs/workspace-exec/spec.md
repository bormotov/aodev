# workspace-exec Specification

## Purpose

Let an operator enable local program execution for agents and control where each program starts.

## Requirements

### Requirement: Program execution requires explicit configuration

The Python CLI and regular HTTP server SHALL register `exec` and `shell` only when `[workspace].exec_enabled = true` and a valid `[workspace].root` is configured. The flag SHALL default to false. Enabling it without a valid root SHALL fail startup. Client and native tool modes SHALL receive both enabled tools. Mode `none` and the conformance profile SHALL omit both tools.

#### Scenario: Workspace enabled for inspection only

- **WHEN** the operator sets a root and omits `exec_enabled`
- **THEN** the agent registry omits both `exec` and `shell`

#### Scenario: Operator enables execution

- **WHEN** execution is enabled with a valid root and the backend supports tools
- **THEN** the model receives both tool specifications and can call either tool

### Requirement: Exec launches one program in the workspace

The tool SHALL accept a required `command` string and an optional `cwd` string. It SHALL split the command using POSIX quoting and launch the resulting program and arguments directly, without validating executable or argument paths against the workspace. Shell expansion and implicit shell interpretation SHALL be disabled. The default startup directory SHALL be the turn's current working directory. A nonempty explicit `cwd` SHALL identify an existing directory within the workspace, either as a path relative to the workspace root or as an absolute path. Absolute paths outside the workspace SHALL be rejected. Both forms SHALL reject paths that escape the workspace or contain a symlink component. The tool description SHALL instruct agents to select the startup directory with `cwd` or rely on the turn's current directory, and SHALL state that `command` is one executable and its literal arguments. The description and `command` parameter help SHALL direct agents to `shell` for built-ins, chains, pipelines, redirections, and expansions. The description SHALL show a call with `command = "make test"` and `cwd = "subdir"` for a program that needs to start in `subdir`.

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
- **THEN** `exec` retains direct execution semantics
- **AND** the agent-facing description directs the agent to pass the directory with `cwd` and the program separately, or use `shell` when the command needs shell syntax

### Requirement: Exec identifies the target of file-not-found launch failures

When an `exec` launch fails because a file was not found, the tool SHALL identify the working directory if the error points to it, or report that the executable could not be launched if the error points to the executable. For an executable failure, it SHALL include a safe display name when available. If the error does not identify the target unambiguously, the diagnostic SHALL describe the launch failure without attributing it to either target.

#### Scenario: Unavailable executable

- **WHEN** an `exec` launch fails with file not found for a program such as `whatever`, including when the first token of shell syntax is treated as a program such as `for`
- **THEN** the reply uses the same diagnostic template and identifies the program by its safe display name

#### Scenario: Executable has a missing interpreter

- **WHEN** the OS reports file not found while launching an existing executable whose interpreter is missing
- **THEN** the reply states that launching the executable failed with file not found

#### Scenario: Working directory is missing

- **WHEN** directory validation or subprocess launch identifies the working directory as missing
- **THEN** the reply identifies the working directory as the missing target and omits its path

#### Scenario: Executable display name cannot be safely shown

- **WHEN** the executable launch fails with file not found and its display name cannot be safely included
- **THEN** the reply identifies the executable launch failure with a generic label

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

### Requirement: Shell interprets POSIX shell commands

The Python `shell` tool SHALL accept a required nonblank `command` string and optional string `cwd`. It SHALL interpret the entire command string in one non-interactive POSIX shell. Its description and command parameter help SHALL identify built-ins, chains, pipelines, redirections, and expansions as shell use cases and direct agents to `exec` for a single executable with literal arguments.

#### Scenario: Shell command chain and pipeline

- **WHEN** the agent calls `shell` with a chain containing `cd` and a pipeline
- **THEN** the shell interprets the chain and pipeline in the same invocation
- **AND** its directory change affects only that invocation

#### Scenario: Invalid shell arguments

- **WHEN** the agent omits `command`, supplies a blank or invalid command value, or sends unknown arguments
- **THEN** the tool reports an argument error before launching the shell

### Requirement: Shell uses the workspace startup directory rules

The `shell` tool SHALL apply the same startup-directory rules as `exec`. Its description SHALL direct agents to use `cwd` to select the startup directory for a script. The workspace check SHALL govern the startup directory. The script and programs it launches SHALL run with the service account's OS permissions.

#### Scenario: Omitted and empty cwd

- **WHEN** the agent omits `cwd` or provides an empty string
- **THEN** the shell starts in the turn's current directory, including the directory selected by a preceding workspace `cd` call

#### Scenario: Explicit cwd

- **WHEN** `cwd` is a workspace-root-relative path or an absolute path to an eligible directory inside the workspace
- **THEN** the shell starts there and the turn's current directory is preserved

#### Scenario: Invalid startup directory

- **WHEN** `cwd` identifies a missing directory, a file, a path outside the workspace, or traverses a symlink
- **THEN** the tool reports an error before launching the shell

### Requirement: Shell applies the workspace execution limits

The `shell` tool SHALL match the `exec` result format, 30-second deadline, and 32 KiB serialized output limit. It SHALL use the same minimal child environment and provide no interactive input. On timeout or turn cancellation it SHALL stop the launched process group and reap the shell. Launch failures SHALL use the existing tool error behavior.

#### Scenario: Shell exits unsuccessfully

- **WHEN** the shell writes to both streams and exits with a nonzero status, including a shell syntax error
- **THEN** the agent receives the streams and exit status in the normal tool result linked to the call

#### Scenario: Output exceeds the limit

- **WHEN** shell output exceeds the result budget
- **THEN** the result stays within 32 KiB and identifies truncation

#### Scenario: Deadline or cancellation with children

- **WHEN** a shell command with children in its process group exceeds the deadline or the turn is cancelled
- **THEN** the process group is stopped and the shell is reaped
- **AND** the tool reports timeout or propagates cancellation through the existing turn lifecycle

### Requirement: Explicit execution directories follow filesystem naming rules

`exec` and `shell` SHALL validate a nonempty `cwd` through the workspace naming rules, including the actual full path used for process launch. An invalid directory name or overlong path SHALL identify `cwd` in the tool error and prevent the child from starting. The existing rules for command strings and omitted or empty `cwd` SHALL continue to apply.

#### Scenario: An explicit working directory contains an invalid name

- **WHEN** either tool receives an otherwise eligible `cwd` with a platform-invalid or overlong name
- **THEN** it returns a directory-name error for `cwd`
- **AND** no subprocess starts

#### Scenario: The launcher needs an overlong full path

- **WHEN** the directory can be opened component by component but the full path passed to the launcher exceeds its applicable limit
- **THEN** the tool returns a path-length error for `cwd`
