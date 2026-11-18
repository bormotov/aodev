# Proposal

## Why

Agents can exercise tool calling with a stub but cannot inspect files in a workspace. Local workspace tools let an agent navigate, list, search and read a directory explicitly selected by the operator, with `echo` available for deterministic tests.

## What Changes

- Add `cd`, `ls`, `grep` and `read` to the Python runtime when an operator configures a workspace root. Relative paths share a working directory for the duration of a turn.
- Keep `echo` as a deterministic test tool, including support for the existing stub backend's `/tool echo` input.
- Use the same tool selection for CLI and HTTP turns, keyed to the backend's declared tool mode.
- Deliver tool results through existing turn events and messages.

## Capabilities

### New Capabilities

- `workspace-tools` covers workspace selection, per-turn navigation, bounded file inspection and deterministic echo.

### Modified Capabilities

- `cli` describes how the default offline command and opt-in workspace tools share the runtime registry.

## Impact

The Python server composition, CLI wiring, HTTP turn runner, configuration, tests and operator documentation are affected. Existing v1 turn events and messages already carry arbitrary tool names, arguments and text results. The workspace root is deployment configuration. The conformance backend and WebUI continue to use the existing contract.
