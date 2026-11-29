# Proposal

## Why

Workspace tools start at the workspace root even when the session belongs to a project, and `exec` defaults to the root even after `cd`. Agents need a consistent working directory and a way to see its absolute path.

## What Changes

- Add a read-only `pwd` tool that returns the absolute current working directory.
- Start each regular turn in the session's project directory when it can be used under the configured workspace root. Fall back to that root when no usable project directory is available.
- Use the same turn-local directory for `cd`, `ls`, `grep`, `read`, `cat`, `edit`, `create`, `write`, and `exec` without an explicit `cwd`. A successful `cd` changes it for later calls in the turn.
- **BREAKING** for existing callers that rely on `exec` without `cwd` always starting at the workspace root. Explicit `exec.cwd` remains relative to the workspace root.

## Capabilities

### New Capabilities

### Modified Capabilities

- `workspace-tools` defines `pwd`, project-aware initial working directories, and turn-local navigation.
- `workspace-exec` uses the turn's current directory as the default process startup directory.

## Impact

- Python workspace tools, CLI turn composition, HTTP turn runner, and regular server tool inventory.
- Existing tool definitions and result events carry `pwd`. The inventory exposes it by name through its existing tool list.
- Workspace configuration still controls which filesystem and execution tools an agent receives.
