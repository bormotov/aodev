# Proposal

## Why

When an `exec` launch fails with a file-not-found error, its reply groups the executable and working directory together. Agents need to know which part of the launch failed, whether they supplied shell syntax or requested a program that is unavailable.

## What Changes

- Identify the requested executable by a safe display name when the launch error points to it. Use the same wording for every program.
- Identify a missing working directory separately when the source of the failure is known.

## Capabilities

### New Capabilities

### Modified Capabilities

- `workspace-exec` will specify how file-not-found errors identify the failed executable or working directory.
- `agent-loop` will allow the sanitized executable display name in this diagnostic.

## Impact

The Python workspace execution adapter and its tests are affected. The diagnostic uses the existing tool reply and history fields.
