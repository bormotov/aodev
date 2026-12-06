# Workspace editing spec delta

## ADDED Requirements

### Requirement: File tools report invalid names before content errors

After checking the argument object's shape and the path's presence and type, `edit`, `create`, and `write` SHALL check the supplied path's name and length constraints before validating content arguments. They SHALL perform preflight checks without modifying the workspace, then recheck applicable constraints at the point of filesystem use.

#### Scenario: Write receives file contents inside the path

- **WHEN** `write` receives a path containing a name that exceeds the filesystem's limit and the required `text` argument is absent
- **THEN** the tool reports the name-length violation in `path`
- **AND** the tool creates no file or parent directory

#### Scenario: Valid path with missing text

- **WHEN** `write` receives a valid path and the required `text` argument is absent
- **THEN** the tool reports the missing text through the existing argument error behavior
- **AND** the workspace remains unchanged

#### Scenario: Invalid leaf below missing directories

- **WHEN** `create` or `write` receives a leaf name containing NUL or exceeding the known name limit below a missing parent
- **THEN** the tool reports the filename problem before creating the missing directories
