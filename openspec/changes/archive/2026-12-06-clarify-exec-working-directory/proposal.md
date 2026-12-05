# Proposal

## Why

Some models call `exec` with shell-style commands such as `cd <project dir> && command`, even though `exec` launches one program directly and already accepts a `cwd` argument. Also, models may supply an absolute project directory as `cwd`, which currently fails even when it is inside the configured workspace. Clear guidance and accepting safe in-workspace absolute paths will reduce failed tool calls.

## What Changes

- Clarify that `command` is one executable and its arguments, not a shell command or command chain.
- Tell agents to select the startup directory with `cwd`, or rely on the turn's current directory, instead of prefixing commands with `cd` or shell operators.
- Allow `cwd` to be either relative to the workspace root or an absolute path inside it; continue rejecting paths outside the workspace and unsafe paths.

## Capabilities

### New Capabilities

### Modified Capabilities

- `workspace-exec`: clarify the model-facing usage guidance for selecting the execution directory and composing commands.

## Impact

- `workspace-exec` specification and the Python `exec` tool description/schema shown to models.
- The `cwd` input's accepted path forms change; no API schema shape change is intended.
