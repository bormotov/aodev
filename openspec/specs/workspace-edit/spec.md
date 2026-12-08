# workspace-edit Specification

## Purpose

Let operators grant agents targeted text replacement within a configured workspace.

## Requirements

### Requirement: Workspace editing requires explicit configuration

The Python `run`, `chat`, and regular HTTP server SHALL register `edit` for client and native tool modes only when `[workspace].edit_enabled` is `true` and `[workspace].root` is valid. The flag SHALL be a TOML boolean, SHALL default to false, and SHALL work independently of `exec_enabled`. Invalid values or enabling editing without a valid root SHALL fail startup. Tool mode `none` and the conformance profile SHALL omit `edit`.

#### Scenario: Inspect without editing

- **WHEN** the operator configures a workspace and omits `edit_enabled` or sets it to false
- **THEN** `edit` is unavailable regardless of `exec_enabled`

#### Scenario: Enable editing alone

- **WHEN** the operator enables editing with a valid root and leaves execution disabled
- **THEN** client and native tool modes receive `edit`
- **AND** `exec` remains unavailable

#### Scenario: Invalid editing configuration

- **WHEN** the editing flag is a non-boolean value or is true without a valid root
- **THEN** `run`, `chat`, and regular server startup report a configuration error

#### Scenario: Unsupported runtime

- **WHEN** editing is enabled and a turn uses tool mode `none` or runs under the conformance profile
- **THEN** the workspace editing tool is absent and the turn cannot modify a file through it

### Requirement: Edit targets an existing workspace file

`edit` SHALL resolve `path` relative to the working directory of the current turn, or from the workspace root when `path` is absolute at or below that root. It SHALL accept only an existing regular file. It SHALL reject absolute paths outside the root, paths above the root, and symbolic links in any component. Paths included in results and errors SHALL be workspace-relative.

#### Scenario: Edit after navigation

- **WHEN** a turn calls `cd` with `src` and then calls `edit` with `path` set to `main.py`
- **THEN** the edit targets `src/main.py` and a subsequent `read` in the turn sees the new text

#### Scenario: Edit with an absolute path inside the workspace

- **WHEN** the turn's current directory is the project and the model passes the absolute path of a file in that project
- **THEN** the edit targets that file once without prepending the current directory again

#### Scenario: Invalid target

- **WHEN** the path is absolute outside the root, escapes the root, traverses a symbolic link, is missing, or names a directory or special file
- **THEN** the call reports a tool error without writing any target

### Requirement: Edit replaces exactly one literal occurrence

`edit` SHALL accept exactly three required strings `path`, `old_text`, and `new_text`. `path` and `old_text` SHALL be nonempty. The tool SHALL replace `old_text` only when the UTF-8 file contains exactly one case-sensitive literal occurrence, counting overlapping occurrences. It SHALL preserve bytes outside the matched text, including line endings. An empty `new_text` SHALL remove the matched text.

#### Scenario: Replace a multiline fragment

- **WHEN** one exact fragment matches, including its line endings
- **THEN** the file contains the replacement and the bytes before and after the fragment remain identical

#### Scenario: Remove a fragment

- **WHEN** a unique match is supplied with an empty `new_text`
- **THEN** the matched text is removed and the file still exists

#### Scenario: Missing or ambiguous match

- **WHEN** the file contains zero matches or more than one match, including overlapping matches
- **THEN** the call reports a tool error and leaves the file unchanged

#### Scenario: Invalid tool input

- **WHEN** an argument is missing, unknown, or of the wrong type, the path or old text is empty, or the file or edit text is invalid UTF-8
- **THEN** the call reports a tool error and leaves the file unchanged

### Requirement: Edit bounds and commits changes atomically

`edit` SHALL limit both the input file and the proposed resulting file to 8 MiB. It SHALL commit a complete replacement atomically, preserve ordinary file permission bits, and leave the original contents intact on failure before commit. Concurrent `edit` calls in the same runtime targeting the same file SHALL validate each replacement against the latest committed contents.

#### Scenario: Edit exceeds a limit or fails before commit

- **WHEN** the source or result exceeds the byte limit, permission is denied, or a write fails before commit
- **THEN** the call reports a tool error and leaves the original file intact

#### Scenario: Two calls compete for one fragment

- **WHEN** two simultaneous calls in the same runtime each replace the same unique fragment with text that removes that fragment
- **THEN** one call succeeds and the other reports that the requested fragment no longer exists

### Requirement: Edit reports its outcome through the existing tool flow

A successful `edit` SHALL return a bounded text confirmation identifying the workspace-relative file and linked to the original call ID. The confirmation SHALL omit the file contents and replacement text. Failures SHALL use the active execution mode's existing tool error behavior. The regular server SHALL report `edit` through the existing tool inventory when configured and registered.

#### Scenario: Edit through a regular HTTP turn

- **WHEN** an enabled backend invokes `edit` successfully during an HTTP turn
- **THEN** the call and result appear in the existing tool events and transcript with matching call IDs
- **AND** the model receives the result and can continue the turn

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

### Requirement: Write creates, appends, or overwrites a UTF-8 file

`write` SHALL take a required nonempty string `path`, a required string `text`, and an optional `mode` of `append` (the default) or `overwrite`. Both modes SHALL create an absent file with exactly the supplied UTF-8 bytes and create any missing parent directories within the workspace. For an existing regular UTF-8 file, append SHALL add the bytes verbatim at EOF, and overwrite SHALL replace the full contents. Both modes SHALL reject non-regular targets and invalid UTF-8 sources.

#### Scenario: Append by default

- **WHEN** the model passes `text` without a mode or explicitly selects `append` on an existing regular UTF-8 file
- **THEN** the UTF-8 bytes are appended to the original bytes with no inserted separator or newline

#### Scenario: Overwrite with text or clear a file

- **WHEN** the model selects `overwrite` on an existing UTF-8 file
- **THEN** the file holds exactly the new text, or zero bytes when the supplied text is empty

#### Scenario: Reject missing or invalid sources

- **WHEN** either write mode encounters a directory, special file, symbolic link, or malformed UTF-8 file at the target, or a missing target whose parent path is blocked by a file or symbolic link
- **THEN** the call reports a tool error and leaves the target as it was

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

### Requirement: File creation and writing validate arguments and paths

Both tools SHALL reject unknown arguments, missing required arguments, invalid types and text that cannot be encoded as UTF-8. Relative paths SHALL resolve from the turn's working directory. An absolute path at or below the workspace root SHALL resolve from the root as if written relative to it; both tools SHALL still require a path that names a file. Both tools SHALL reject absolute paths outside the root, paths above the workspace root and symbolic links in any component. Paths reported in results and errors SHALL be workspace-relative.

#### Scenario: Reject invalid arguments

- **WHEN** a call supplies an empty path, an unknown argument, a non-string argument, unencodable text, or a write mode outside the supported values
- **THEN** the call reports a tool error and makes no change

#### Scenario: Create and write with an absolute path inside the workspace

- **WHEN** a call supplies the absolute path of a destination at or below the workspace root
- **THEN** the tool creates or writes that destination as if the corresponding workspace-relative path had been supplied
- **AND** the project directory is not prepended a second time

#### Scenario: Reject paths outside the workspace

- **WHEN** a call supplies an absolute path outside the root, traverses above the root or encounters a symbolic link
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
