# Tasks

## 1. Filesystem naming rules

- [x] 1.1 Add shared Python validation using runtime filesystem encoding and per-directory limits. Verify NUL, unencodable names, platform-valid newlines, exact length boundaries, multibyte lengths, differing parent limits and unavailable limits.
- [x] 1.2 Add bounded filename, directory-name and path-length diagnostics for preflight and native filesystem failures. Verify the reported field, reason and known limit, and verify that raw path content is excluded and unrelated errors retain their classification.

## 2. Workspace tools

- [x] 2.1 Apply validation in shared descriptor-relative traversal for `cd`, `ls`, `grep`, `read`, and `cat`. Verify every entry point, including a long intermediate component, missing targets, symlinks and a valid deep path resolved by components.
- [x] 2.2 Preflight `edit`, `create`, and `write` before content validation and repeat checks at use. Verify a relative DevBeam-shaped path with an overlong component and missing `text`, a valid path with missing `text`, invalid leaves below absent parents, and successful publication at the name limit. Verify that filename preflight failures leave files and directories untouched.
- [x] 2.3 Validate explicit `exec` and `shell` `cwd` names and the full launch path. Verify directory-name and path-length failures prevent subprocess startup. Verify omitted and empty `cwd` use the turn directory and command arguments retain their current handling.

## 3. Change-plan directory fields

- [x] 3.1 Add name and applicable path checks for workspace and project `directory` fields during submission and application. Verify field-level diagnostics for both kinds, directories under a workspace planned in the same submission, and an application-time rejection when the destination limit changes.

## 4. Integration verification

- [x] 4.1 Run the affected workspace and change-plan suites through `uv run pytest`. Verify through regular CLI and HTTP turns that the same invalid filename is reported through the existing tool result with its call ID.
