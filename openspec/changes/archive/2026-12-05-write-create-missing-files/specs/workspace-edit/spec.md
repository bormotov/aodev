# Spec Delta

## RENAMED Requirements

- FROM: `### Requirement: Write appends or overwrites an existing UTF-8 file`
- TO: `### Requirement: Write creates, appends, or overwrites a UTF-8 file`

## MODIFIED Requirements

### Requirement: Write creates, appends, or overwrites a UTF-8 file

`write` SHALL take a required nonempty string `path`, a required string `text`, and an optional `mode` of `append` (the default) or `overwrite`. Both modes SHALL create an absent file with exactly the supplied UTF-8 bytes and create any missing parent directories within the workspace. For an existing regular UTF-8 file, append SHALL add the bytes verbatim at EOF, and overwrite SHALL replace the full contents. Both modes SHALL reject non-regular targets and invalid UTF-8 sources.

#### Scenario: Append by default

- **WHEN** the model passes `text` without a mode or explicitly selects `append` on an existing regular UTF-8 file
- **THEN** the UTF-8 bytes are appended to the original bytes with no inserted separator or newline

#### Scenario: Overwrite with text or clear a file

- **WHEN** the model selects `overwrite` on an existing UTF-8 file
- **THEN** the file holds exactly the new text, or zero bytes when the supplied text is empty

#### Scenario: Create a file with default options

- **WHEN** the model calls `write` with a relative path to an absent file and supplies multiline Unicode text without specifying a mode
- **THEN** the target is created with exactly the supplied UTF-8 bytes, including its original line endings

#### Scenario: Create a file with missing parent directories

- **WHEN** the model selects either supported mode for an absent file below one or more missing directories
- **THEN** the missing directories and target are created under the workspace
- **AND** a subsequent read sees exactly the supplied text

#### Scenario: Create an empty file

- **WHEN** the model supplies an empty string for an absent file in either mode
- **THEN** the target is a zero-byte regular file

#### Scenario: Reject missing or invalid sources

- **WHEN** either write mode encounters a directory, special file, symbolic link, or malformed UTF-8 file at the target, or a missing target whose parent path is blocked by a file or symbolic link
- **THEN** the call reports a tool error and leaves the target as it was

## ADDED Requirements

### Requirement: Write publishes new files without replacing concurrent creations

When `write` creates a file, it SHALL publish the complete contents atomically and fail if another writer occupies the destination before publication. Parent directories created before a failure or cancellation can remain.

#### Scenario: Another writer creates the destination first

- **WHEN** an external writer creates the target after `write` observes its absence but before publication
- **THEN** `write` reports a tool error and preserves the other writer's file in either mode

#### Scenario: Concurrent append calls in the same runtime

- **WHEN** two `write` calls in the same runtime append distinct text to the same initially absent path
- **THEN** both calls succeed and the file contains both additions in commit order

#### Scenario: Creation fails before publication

- **WHEN** preparing the new file fails or cancellation prevents publication
- **THEN** no partial target is published
