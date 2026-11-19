# Proposal

## Why

Agents can inspect the configured workspace and need a way to run programs there, for example to execute a project check.

## What Changes

- Add an operator-enabled `exec` agent tool for running one program and collecting its outcome.
- Use `workspace.root` as the default working directory. Allow a per-call `cwd` within that root.
- Expose tool availability through the existing registry and inventory. Bound runtime and captured output.

## Capabilities

### New Capabilities

- `workspace-exec` covers local program execution, startup directory selection, and process results.

### Modified Capabilities

## Impact

Python configuration, tool composition, subprocess lifecycle, tool inventory tests, and operator documentation are affected. Existing tool calls, results and events carry the new tool through the v1 API.
