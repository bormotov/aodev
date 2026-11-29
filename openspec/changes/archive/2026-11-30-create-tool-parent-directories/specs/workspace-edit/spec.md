# Spec Delta

## MODIFIED Requirements

### Requirement: Create makes a new UTF-8 workspace file

`create` SHALL take a required nonempty string `path` and optional string `text` defaulting to the empty string. It SHALL create missing parent directories within the workspace before atomically publishing a new file containing exactly the UTF-8 encoding of `text`. It SHALL fail if the target is occupied or a parent component is not a directory or is a symbolic link.

#### Scenario: Create an empty file

- **WHEN** the model supplies only `path` at an unused destination within the workspace
- **THEN** a zero-byte regular file is created

#### Scenario: Create with initial text

- **WHEN** the model navigates to `notes` and creates `today.txt` with multiline Unicode text
- **THEN** a subsequent `read` in the same turn finds `notes/today.txt` and returns the supplied text with its original line endings

#### Scenario: Existing destination or missing parent

- **WHEN** the destination already exists, including a directory or a dangling symlink
- **THEN** the call reports a tool error and creates or modifies no target or parent directory

#### Scenario: Create with missing parent directories

- **WHEN** the model creates `notes/2026/today.txt` with multiline Unicode text and one or more parent directories do not exist
- **THEN** the missing parent directories and `today.txt` are created within the workspace
- **AND** a subsequent `read` in the same turn finds the supplied text with its original line endings

#### Scenario: Parent component is not a directory

- **WHEN** a parent component is a file or symbolic link
- **THEN** the call reports a tool error and does not publish or modify the target file

#### Scenario: Parent creation or file publication fails

- **WHEN** a permission error or other filesystem failure prevents creating a required parent directory or publishing the file
- **THEN** the call reports a tool error and no partial target file is published
