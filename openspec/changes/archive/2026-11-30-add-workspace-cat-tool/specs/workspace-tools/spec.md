# Spec Delta

## ADDED Requirements

### Requirement: cat returns UTF-8 text from a single workspace file

The `cat` tool SHALL accept one required string `path`, use the workspace path and call limits, and return a regular file's UTF-8 text starting at the beginning, preserving line endings. It SHALL report invalid UTF-8 and reads exceeding the input budget as tool errors. The result SHALL use the original tool call ID.

#### Scenario: Read past the default read line count

- **WHEN** a model calls `cat` on a file with more than 200 lines whose text fits within the output limit
- **THEN** the result contains all lines with their original line endings, including the original presence or absence of a final newline

#### Scenario: Read after navigating

- **WHEN** the model calls `cd` with `src` and then calls `cat` with `path` set to `notes.txt`
- **THEN** the tool reads `src/notes.txt` within the workspace

#### Scenario: Read an empty file

- **WHEN** the model calls `cat` on an empty regular file
- **THEN** the call succeeds with empty text

#### Scenario: Invalid arguments or file

- **WHEN** the model supplies an invalid path or an extra field, or targets a missing file, a symbolic link, a non-regular file or a file with malformed UTF-8
- **THEN** the call reports a tool error

#### Scenario: Text exceeds the output limit

- **WHEN** a valid UTF-8 file fits within the 8 MiB input budget and its text exceeds 32 KiB
- **THEN** the result contains a valid UTF-8 prefix and an explicit truncation marker within the 32 KiB output limit

#### Scenario: File exceeds the input budget

- **WHEN** `cat` targets a file larger than 8 MiB
- **THEN** the call reports a read-limit error

## MODIFIED Requirements

### Requirement: Workspace tools are enabled by local configuration

The Python CLI and regular HTTP server SHALL enable `cd`, `ls`, `grep`, `read` and `cat` only when `[workspace].root` names an existing absolute directory in the effective configuration. An invalid root SHALL produce a startup configuration error for turn commands and the regular server. Both entry points SHALL advertise and execute their registered tools for client and native tool modes. Tool mode `none` SHALL receive an empty tool list.

#### Scenario: Workspace configured for a tool-capable backend

- **WHEN** the operator configures a workspace root and a turn uses a tool-capable backend
- **THEN** the model receives the `cd`, `ls`, `grep`, `read` and `cat` tool specifications and the runtime can execute their calls

#### Scenario: Workspace omitted or tools unsupported

- **WHEN** no workspace root is configured
- **THEN** the five workspace tools are absent
- **AND** a backend with tool mode `none` can generate a reply with an empty tool list even when a workspace is configured

#### Scenario: Invalid root

- **WHEN** the configured root is relative, missing or points to a file
- **THEN** `run`, `chat` and the regular server report a configuration error before executing a turn or accepting requests

#### Scenario: Workspace root is inherited from an earlier source

- **WHEN** a config file sets an absolute workspace root and a later file changes a server option only
- **THEN** the application uses the workspace root from the earlier file

#### Scenario: Workspace tool inventory

- **WHEN** the regular server builds its inventory from a tool-capable backend and a configured workspace root
- **THEN** `GET /v1/inventory` lists `cat` as available

#### Scenario: Conformance profile

- **WHEN** the server runs in the conformance profile
- **THEN** the profile does not advertise `cat`
