# Spec Delta

## MODIFIED Requirements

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
