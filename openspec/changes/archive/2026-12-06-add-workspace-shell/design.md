# Design

## Context

`ExecTool` in `aodev_server.workspace` uses `shlex.split` and passes the resulting arguments to `Popen`. It validates `cwd` with the workspace directory walker. The subprocess call currently blocks the async turn, and timeout calls `proc.kill()` on the immediate child. Shell pipelines make process-group cleanup and cancellation especially important.

## Goals / Non-Goals

**Goals**

- Give the model a concrete tool choice at selection time and when filling the `command` and `cwd` arguments.
- Reuse directory validation, result formatting, and subprocess lifecycle logic for both entry points.

**Non-Goals**

- Interactive terminals, persistent shell state, and configurable shell dialects.

## Decisions

- Put the direct-execution rule first in the `exec` description. Include `{"command":"make test","cwd":"subdir"}` as an example of running one program in another directory. Put the POSIX script rule first in the `shell` description, with a pipeline example such as `{"command":"git status --short | wc -l","cwd":"subdir"}`. Both command fields point to the other tool for its use case. Keeping direct argv parsing preserves quoted arguments and literal metacharacters. Heuristic detection or automatic fallback would make the interpretation of existing inputs unpredictable.
- Invoke `/bin/sh -c` explicitly with the whole script as one argument. This gives the supported Unix deployment targets a consistent dialect and avoids dependence on the service account's login shell. Use the existing `build_tools` execution branch so CLI turns, HTTP turns, and execution-enabled inventory snapshots expose the same definitions. The existing opt-in already grants direct execution of a shell executable, so it can grant the dedicated tool without a second permission setting.
- Use async subprocess execution with a new process session and shared workspace-directory validation. Drain both output streams while keeping bounded data for the result. On deadline or cancellation, signal the process group and reap the direct child. Preserve the existing command result format, minimal child environment, and safe error reporting with the invoking tool name. Moving the current blocking wait to a worker thread alone would leave cancellation and subprocess cleanup uncoupled.

## Risks / Trade-offs

- Model instructions influence tool selection. Cover the descriptions and literal argv behavior with deterministic tests. Exercise the reported `cd … && …` case with a representative model when one is available.
- A shell process may spawn children that retain output pipes. Cover deadline and cancellation with a command that spawns children in the launched process group, and assert prompt completion and cleanup.

## Migration Plan

Existing `[workspace].exec_enabled = true` deployments receive `shell` on upgrade. Rollback restores the previous registry using the same configuration and stored data.
