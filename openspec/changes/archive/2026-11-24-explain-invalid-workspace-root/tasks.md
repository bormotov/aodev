# Tasks

## 1. Configured path validation and logging

- [x] 1.1 Report configured path, failed access, and recovery guidance for workspace, WebUI, log, and database paths; verify write access when workspace edit/write tools are enabled.
- [x] 1.2 Log missing or inaccessible optional Skill catalog roots with the path and underlying filesystem reason while preserving skip behavior.

## 2. Launcher failure diagnostics

- [x] 2.1 Include recent safe child output in the launcher exit error, remove the vague preceding-output reference, and test API errors, silent exits, and URL filtering.

## 3. Integration checks

- [x] 3.1 Run `just py-lint` and focused configuration and launcher tests; verify the user's managed config is not changed by these tests.
