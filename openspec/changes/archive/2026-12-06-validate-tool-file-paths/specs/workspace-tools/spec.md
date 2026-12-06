# Workspace tools spec delta

## ADDED Requirements

### Requirement: Workspace tool paths follow destination filesystem constraints

`cd`, `ls`, `grep`, `read`, `cat`, `edit`, `create`, and `write` SHALL validate each supplied file and directory component against the active platform's filename rules and destination filesystem limits. The tools SHALL use platform-reported constraints in their native units. Full-path limits SHALL apply where the filesystem operation consumes a full path.

#### Scenario: A multibyte name exceeds the limit

- **WHEN** a path component exceeds the destination filesystem's name limit in its native units
- **THEN** the tool reports a filename or directory-name length error, even if the number of displayed characters is within the limit

#### Scenario: A name lies at the limit

- **WHEN** a name uses exactly the reported maximum in the filesystem's native units and satisfies all other rules
- **THEN** the tool accepts the name and proceeds with the operation

#### Scenario: A name includes a valid newline

- **WHEN** the target filesystem permits newlines in names and the supplied name is otherwise valid
- **THEN** the tool preserves the newline and uses the name as supplied

#### Scenario: A required full path exceeds its limit

- **WHEN** a filesystem operation requires a full path and the actual path plus any platform-required terminator exceeds the limit
- **THEN** the tool reports a path-length error
- **AND** a component-by-component lookup is subject to the limits of the paths it actually passes to the filesystem

### Requirement: Invalid tool filenames and paths have specific diagnostics

For invalid names or overlong paths, tools SHALL produce an error through the existing tool result that identifies the argument and the specific reason. For a length limit known at runtime, the error SHALL include the limit and unit. Error messages SHALL omit raw argument values and private absolute paths. Missing targets, permission failures and workspace containment violations SHALL keep their existing classifications.

#### Scenario: A component contains an invalid character or reserved name

- **WHEN** the tool receives a name containing NUL, a name that cannot be represented in the filesystem encoding, or a name reserved by the platform
- **THEN** the error identifies the path argument and the specific name violation

#### Scenario: Filesystem rejects a path during the operation

- **WHEN** preflight has no applicable limit or the filesystem rejects a name during use despite preflight
- **THEN** a confirmed filename or path-length failure is reported in the same tool error format

#### Scenario: A valid name identifies a missing file

- **WHEN** the named file is absent and the path meets the naming rules
- **THEN** the tool reports the missing file through its existing error handling
