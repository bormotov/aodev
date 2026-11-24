# Proposal

## Why

The launcher currently reports that the API exited and refers users to earlier `[api]` output. When an older configuration points `workspace.root` at a directory that has moved or been removed, the operator must find that output and infer how to recover.

## What Changes

- Validate configured paths against the access they require and include the exact path, access problem, and repair guidance in startup errors.
- Check workspace write access at startup when edit or write tools are enabled; surface failures for log, database, and WebUI paths with their required access.
- Log skipped optional Skill catalog roots with their path and filesystem reason.
- When a child process exits during launch, include its recent diagnostic output in the launcher error instead of referring vaguely to preceding output.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `workspace-tools`: make invalid-root errors identify the configured value and repair options.
- `managed-configuration`: report configured file-path access failures with the path and required access.
- `dev-launcher`: surface child startup diagnostics directly when reporting an unexpected exit.

## Impact

Python configuration validation, Skill catalog logging, the development launcher and their tests, and the existing OpenSpec capability specs. No configuration migration or fallback behavior is introduced.
