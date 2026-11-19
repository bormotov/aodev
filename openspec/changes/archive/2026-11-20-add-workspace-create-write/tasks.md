# Tasks

## 1. Workspace file operations

- [x] 1.1 Implement the `create` and `write` tool schemas and input validation in `aodev_server.workspace`. Verify that the schemas and invocation agree on required fields, defaults, accepted modes, unknown fields, types, and UTF-8 encodability.
- [x] 1.2 Implement exclusive atomic creation in an existing parent directory using descriptor-relative traversal and a staged file. Add tests for empty and Unicode content, creation after `cd`, occupied names including dangling links, missing parents, and simultaneous creation at one path.
- [x] 1.3 Implement append and overwrite with bounded UTF-8 reads and the shared replacement path. Verify exact byte preservation in append, full replacement and clearing in overwrite, ordinary permission preservation, and rejection of missing, nonregular, or invalid UTF-8 targets.
- [x] 1.4 Test both tools against absolute paths, traversal, symlinked parents and leaves, byte limits, staging failures, and cancellation before commit. Verify temporary file cleanup, workspace-relative outcome messages, concurrent appends, and serialization with `edit`. Run the existing workspace editing tests to check for regressions.

## 2. Configuration and registration

- [x] 2.1 Load `[workspace].write_enabled` and wire it through `run`, `chat`, regular server inventory, and turn registration. Extend configuration, composition, and CLI tests for valid and invalid flags, independence from `edit_enabled` and `exec_enabled`, client and native modes, and exclusion from tool mode `none` and the conformance profile.
- [x] 2.2 Update `AGENTS.md` and `docs/aodev.example.toml` with the flag, tool arguments, UTF-8 and size rules, and permission behavior. Verify the documented configuration against the config and registry tests.
- [x] 2.3 Extend the regular HTTP integration coverage with a scripted backend that creates and writes a file. Assert inventory visibility, exact file bytes, call IDs and matching tool authors in events and persisted messages, and turn continuation after results.

## 3. Project verification

- [x] 3.1 Run `just py-lint`, `just py-test`, `just api-lint`, and `just conformance` against the loopback conformance server. Verify the existing generic HTTP contract with its filesystem-free profile.
