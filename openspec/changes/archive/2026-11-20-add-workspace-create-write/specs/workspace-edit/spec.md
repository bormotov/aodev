# Spec Delta

## ADDED Requirements

### Requirement: File creation and writing require explicit configuration

The Python CLI turn commands and regular HTTP server SHALL register `create` and `write` for client and native tool modes when `[workspace].write_enabled` is true and the workspace root is valid. The TOML boolean SHALL default to false and be independent of `edit_enabled` and `exec_enabled`. A non-boolean value or enabling it without a valid root SHALL fail startup. Tool mode `none` and the conformance profile SHALL omit both tools.

#### Scenario: Existing editing permission

- **WHEN** a workspace has `edit_enabled = true` and omits `write_enabled` or sets it to false
- **THEN** `edit` is available to tool-capable backends and `create` and `write` are absent

#### Scenario: Enable creation and writing

- **WHEN** an operator configures a valid root and sets only `write_enabled = true`
- **THEN** client and native tool modes receive `create` and `write`
- **AND** `edit` and `exec` are absent

#### Scenario: Invalid configuration

- **WHEN** `write_enabled` is a non-boolean value or true without a valid root
- **THEN** `run`, `chat`, and the regular HTTP server report a configuration error at startup

#### Scenario: Unsupported runtime

- **WHEN** writing is enabled and a turn uses tool mode `none` or the service runs under the conformance profile
- **THEN** both tools are absent and the conformance profile performs no workspace file mutations

### Requirement: Create makes a new UTF-8 workspace file

`create` SHALL take a required nonempty string `path` and optional string `text` defaulting to the empty string. The parent directory SHALL already exist. The tool SHALL publish a new file containing exactly the UTF-8 encoding of `text` and SHALL fail if any directory entry already occupies the target path.

#### Scenario: Create an empty file

- **WHEN** the model supplies only `path` at an unused destination within an existing directory
- **THEN** a zero-byte regular file is created

#### Scenario: Create with initial text

- **WHEN** the model navigates to `notes` and creates `today.txt` with multiline Unicode text
- **THEN** a subsequent `read` in the same turn finds `notes/today.txt` and returns the supplied text with its original line endings

#### Scenario: Existing destination or missing parent

- **WHEN** the destination already exists, including a directory or a dangling symlink, or its parent directory is missing
- **THEN** the call reports a tool error and creates or modifies no target or parent directory

### Requirement: Write appends or overwrites an existing UTF-8 file

`write` SHALL take a required nonempty string `path`, a required string `text`, and an optional `mode` of `append` (the default) or `overwrite`. Its target SHALL be an existing regular UTF-8 file. Append SHALL add the encoded text verbatim at EOF. Overwrite SHALL replace the full contents with the encoded text. Both modes SHALL reject a missing target or invalid UTF-8 source.

#### Scenario: Append by default

- **WHEN** the model passes `text` without a mode or explicitly selects `append`
- **THEN** the UTF-8 bytes are appended to the original bytes with no inserted separator or newline

#### Scenario: Overwrite with text or clear a file

- **WHEN** the model selects `overwrite` on an existing UTF-8 file
- **THEN** the file holds exactly the new text, or zero bytes when the supplied text is empty

#### Scenario: Reject missing or invalid sources

- **WHEN** either write mode targets a missing file, directory, special file, or malformed UTF-8 file
- **THEN** the call reports a tool error and leaves the target as it was

### Requirement: File creation and writing validate arguments and paths

Both tools SHALL reject unknown arguments, missing required arguments, invalid types and text that cannot be encoded as UTF-8. Paths SHALL resolve from the turn's working directory. Both tools SHALL reject absolute paths, paths above the workspace root and symbolic links in any component. Paths reported in results and errors SHALL be workspace-relative.

#### Scenario: Reject invalid arguments

- **WHEN** a call supplies an empty path, an unknown argument, a non-string argument, unencodable text, or a write mode outside the supported values
- **THEN** the call reports a tool error and makes no change

#### Scenario: Reject paths outside the workspace

- **WHEN** a call supplies an absolute path, traverses above the root or encounters a symbolic link
- **THEN** it reports a tool error without creating or writing a target

### Requirement: File creation and writing have bounded atomic commits

`create` and `write` SHALL limit the result to 8 MiB, and `write` SHALL also limit the source to 8 MiB. Each tool SHALL publish complete contents atomically and leave the target as it was on failure or cancellation before commit. Writes SHALL preserve ordinary file permission bits. Mutations by `create`, `write`, and `edit` in the same runtime SHALL serialize for the same target and use the latest committed state.

#### Scenario: Limit or failure before commit

- **WHEN** a source or result exceeds its byte limit, or a permission failure, staging failure, or cancellation prevents commit
- **THEN** the target stays absent for creation or retains its original contents for writing

#### Scenario: Two calls create one path

- **WHEN** two calls concurrently create the same unused path
- **THEN** only one call succeeds and the resulting file contains that call's complete text

#### Scenario: Two calls append to one file

- **WHEN** two calls in the same runtime concurrently append distinct text to the same file
- **THEN** the result contains both complete additions in commit order and retains the original permission bits

#### Scenario: Write and edit share the latest contents

- **WHEN** a write commits before a concurrent edit validates a match in the same file
- **THEN** the edit uses the contents committed by the write

### Requirement: File creation and writing use the existing tool flow

Successful calls SHALL return a result linked to the original call ID. The result's bounded text SHALL identify the workspace-relative target without echoing file contents or input text. Failures SHALL follow the active tool mode's existing error behavior. The regular server SHALL list the tools in its existing inventory when registered.

#### Scenario: Create and write through an HTTP turn

- **WHEN** a backend calls the registered tools during an HTTP turn
- **THEN** the existing tool events and saved transcript associate each result with its call ID and registered tool author
- **AND** the backend receives the results and can continue the turn
