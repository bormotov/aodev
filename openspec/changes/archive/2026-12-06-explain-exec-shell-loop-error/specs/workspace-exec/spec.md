# Spec Delta

## ADDED Requirements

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
