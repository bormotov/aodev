# Tasks

## 1. Workspace execution

- [x] 1.1 Share startup-directory validation, bounded output capture, async process-group cleanup, and outcome formatting. Run `test_exec.py` to verify existing direct execution, and cover cancellation as well as timeout with a child in the launched process group.
- [x] 1.2 Add the `shell` tool with explicit POSIX interpretation and reciprocal model-facing guidance in both tool descriptions and command fields. Cover schemas, quoted literal arguments in `exec`, shell chains and pipelines, nonzero status, output limits, child cleanup, and omitted, explicit, and invalid `cwd` in workspace tool tests.

## 2. Registration and operator documentation

- [x] 2.1 Register both tools in the existing execution-enabled branch of `build_tools`. Verify availability in client and native modes, omission when disabled or in tool mode `none` or conformance, and exposure through the regular inventory. Add a scripted HTTP turn that calls `shell` with `cwd` and receives the result through the existing tool events.
- [x] 2.2 Update `docs/aodev.example.toml` and `AGENTS.md` with the shared opt-in, the tool selection examples, and both supported forms of explicit `cwd`. Check the examples against the tool schemas and registry behavior.
