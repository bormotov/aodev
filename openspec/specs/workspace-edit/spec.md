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

`edit` SHALL resolve `path` relative to the working directory of the current turn and accept only an existing regular file. It SHALL reject absolute paths, paths above the root, and symbolic links in any component. Paths included in results and errors SHALL be workspace-relative.

#### Scenario: Edit after navigation

- **WHEN** a turn calls `cd` with `src` and then calls `edit` with `path` set to `main.py`
- **THEN** the edit targets `src/main.py` and a subsequent `read` in the turn sees the new text

#### Scenario: Invalid target

- **WHEN** the path is absolute, escapes the root, traverses a symbolic link, is missing, or names a directory or special file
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
