# Proposal

## Why

Agents can replace a known fragment in a workspace file, but they have no dedicated way to create a file or write text to the end of an existing one. Dedicated UTF-8 file tools let agents perform these operations with a scoped permission independent of command execution.

## What Changes

- Add `create` to create a new workspace file with optional initial text. Omitting the text creates an empty file.
- Add `write` for existing workspace files. It appends by default and also accepts an explicit `overwrite` mode.
- Gate both tools behind `[workspace].write_enabled`, a separate opt-in for file creation and whole-file writes.
- Follow the workspace's turn-local path rules and use the existing tool result, error, and inventory flows.

## Capabilities

### New Capabilities

### Modified Capabilities

- `workspace-edit` extends workspace file mutation with UTF-8 file creation and writing.

## Impact

The Python workspace implementation, configuration, CLI and HTTP tool registration, tests, and operator documentation are affected. The existing HTTP API already carries registered tool names, call arguments, and results, so the public routes and payload schemas can represent both tools as they stand.
