# Proposal

## Why

Agents still send chains such as `cd subdir && make test` to `exec` despite its current instructions. Commands that need shell syntax need an explicit tool, and simple commands need a concrete example of how to select their starting directory.

## What Changes

- Add `shell` for POSIX shell commands, with a required `command` and the same optional `cwd` as `exec`.
- Make the model-facing descriptions and parameter help explain when to use each tool. Show `exec` with `command: "make test"` and `cwd: "subdir"` for the reported case.
- Register both tools under the existing `[workspace].exec_enabled` opt-in. Give `shell` the workspace startup-directory checks and process limits specified for `exec`.

## Capabilities

### New Capabilities

### Modified Capabilities

- `workspace-exec` covers direct program execution, explicit shell execution, and tool selection.

## Impact

- Python workspace tool definitions, process execution, turn and inventory registries, tests, and operator documentation.
- Existing execution-enabled deployments gain a `shell` entry in the tool registry and applicable inventory responses. The existing configuration fields and HTTP schemas support this addition.
