# Tasks

## 1. Implement subprocess execution

- [x] 1.1 Define the tool schema and validate arguments. Resolve and hold the root-relative working directory through program startup. Test default and explicit directories, behavior after `cd`, quoted arguments, invalid inputs, symlinks, path replacement, and launch failures.
- [x] 1.2 Add subprocess lifecycle and result serialization. Test stdout and stderr, nonzero exit, signal termination, output limits, deadline and cancellation, descendant cleanup, and omission of service credentials from the child environment.

## 2. Connect the configuration and runtime

- [x] 2.1 Validate `[workspace].exec_enabled` and wire it through CLI turns, HTTP turns and the System inventory. Test enabled and disabled configurations, missing root, client and native backend advertisement, mode `none`, and the conformance profile. Document configuration, startup directory and permission behavior in the example config and AGENTS.md.
- [x] 2.2 Add a deterministic HTTP integration test that runs a harmless fixture program through the agent tool registry and verifies `tool.called`, `tool.returned`, persisted results, and model continuation.

## 3. Verify integration

- [x] 3.1 Run Python lint and tests and the existing HTTP conformance suite. Verify subprocess lifecycle tests on the supported macOS and Linux targets.
