# Tasks

## 1. Workspace file editing

- [x] 1.1 Add the `EditTool` argument schema and the bounded UTF-8 replacement operation in `aodev_server.workspace`. Cover exact multiline and Unicode matching, original line endings, empty replacement, overlapping matches, no match, invalid arguments, and source and result byte limits in workspace tests.
- [x] 1.2 Resolve the destination relative to the turn directory and commit through a temporary sibling. Cover safe parent traversal, absolute and escaping paths, symlinks, missing targets, directories and special files, preservation of permissions, and original contents and temporary-file cleanup after an injected pre-commit failure.
- [x] 1.3 Share synchronization across turn registries for the same workspace. Verify that two competing calls cannot both replace the same fragment and that cancellation observed before commit leaves the file intact. Exercise cleanup and descriptor-relative operations on macOS and Linux.

## 2. Configuration and turn integration

- [x] 2.1 Load `[workspace].edit_enabled` as a strict, default-false boolean and wire it through `run`, `chat`, regular HTTP turn composition, and inventory. Test valid and invalid settings, independence from `exec_enabled`, client and native tool modes, mode `none`, and that the conformance registry cannot write to the workspace. Document the setting, filesystem requirements, and replacement behavior in `docs/aodev.example.toml` and `AGENTS.md`.
- [x] 2.2 Add a deterministic regular-server integration test with a scripted backend. Verify `/v1/inventory`, the changed fixture, `tool.called` and `tool.returned`, the persisted tool result with the original call ID and registered author, and model continuation after the result. Keep the implementation-agnostic conformance coverage for the existing tool event, transcript, and inventory contracts.

## 3. Verification

- [x] 3.1 Run `just py-lint`, `just py-test`, `just api-lint`, and `just conformance-py`. Verify the registered tool is exposed through the existing API shapes.
