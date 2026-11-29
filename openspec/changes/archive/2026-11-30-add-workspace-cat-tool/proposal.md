# Proposal

## Why

A model attempted to call `cat` while inspecting files, but the workspace registry only offered `read` for file contents. A dedicated `cat` call gives models a familiar way to request the contents of a small text file in one step.

## What Changes

- Add `cat` to the read-only workspace tool set for Python CLI and regular HTTP turns with a configured workspace and a tool-capable backend.
- Accept one relative `path` and return the file's UTF-8 text from the beginning, preserving line endings and using the existing workspace path and byte limits.
- Keep `read` available for line ranges. Advertise `cat` under its own name and expose it through the existing tool inventory when registered.

## Capabilities

### New Capabilities

### Modified Capabilities

- `workspace-tools` gains `cat` for bounded whole-file text reads under the existing workspace configuration.

## Impact

The Python workspace tool implementation, shared tool registry, tests and workspace configuration documentation are affected. The existing HTTP inventory and turn event schemas already accept tool names as strings and cover the new entry.
