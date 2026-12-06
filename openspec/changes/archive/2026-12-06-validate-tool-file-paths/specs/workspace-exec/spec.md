# Workspace execution spec delta

## ADDED Requirements

### Requirement: Explicit execution directories follow filesystem naming rules

`exec` and `shell` SHALL validate a nonempty `cwd` through the workspace naming rules, including the actual full path used for process launch. An invalid directory name or overlong path SHALL identify `cwd` in the tool error and prevent the child from starting. The existing rules for command strings and omitted or empty `cwd` SHALL continue to apply.

#### Scenario: An explicit working directory contains an invalid name

- **WHEN** either tool receives an otherwise eligible `cwd` with a platform-invalid or overlong name
- **THEN** it returns a directory-name error for `cwd`
- **AND** no subprocess starts

#### Scenario: The launcher needs an overlong full path

- **WHEN** the directory can be opened component by component but the full path passed to the launcher exceeds its applicable limit
- **THEN** the tool returns a path-length error for `cwd`
