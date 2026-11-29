# Tasks

## 1. Workspace tools

- [x] 1.1 Initialize each workspace instance with an optional validated project directory under its configured root and register the argument-free `pwd` tool. Extend workspace and composition tests to verify absolute results and call IDs, valid and failed `cd`, invalid arguments, client and native registration, and omission when workspace tools are disabled.
- [x] 1.2 Start implicit `exec` in the current directory using the existing directory checks. Update `test_exec.py` and `test_exec_integration.py` to verify startup before and after `cd`, behavior with an empty `cwd`, root-relative explicit overrides, rejected directories, and preservation of the turn's directory after an override. Document the tool and startup behavior in `docs/aodev.example.toml` and `AGENTS.md`.

## 2. Turn integration

- [x] 2.1 Use the resolved stored session project to initialize workspace tools in CLI `run` and `chat`. Verify with CLI tests that a continued project session starts in its project directory, a session without an eligible directory starts at the root, and each chat message gets a fresh working directory.
- [x] 2.2 Initialize workspace tools from the resolved project context in the HTTP turn runner. Verify in regular-server tests that project and root fallback turns report the correct directory, two turns navigate independently, read and mutation tools resolve relative targets from the selected directory, and `pwd` uses the standard tool result flow. Verify the regular inventory lists `pwd` when enabled and the conformance inventory omits it.

## 3. Verification

- [x] 3.1 Run the focused server tests for workspace reads and mutations, command execution, composition, projects, and CLI, then run `just py-lint` and `just conformance-py` to check the existing shared API contract.
