# Design

## Context

CLI and HTTP turns build a registry through `build_tools`. The System inventory uses the same composition for its registry snapshot. The read-only workspace adapter already walks directories using descriptor-relative opens. Tool results reach the model and transcript as text through `ToolResult`.

## Goals / Non-Goals

**Goals** include a shared execution configuration, a per-call startup directory and reliable cleanup of bounded, noninteractive subprocesses.

**Scope** is local execution on the Python service host. The working-directory check governs where the process starts. The process runs with the service account's OS permissions.

## Decisions

1. Load and validate `exec_enabled` alongside the workspace root. Give it to the same composition path for CLI, regular HTTP turns and the inventory snapshot. Opt-in keeps deployments that previously enabled only file inspection from acquiring program execution at upgrade.
2. Expose string parameters for `command` and `cwd` so native adapters with primitive schema support can register the tool. Parse quoting with the standard library and pass an argument vector to the executable. Use the selected working directory for relative executable paths and a controlled PATH for bare program names. Use an explicit child environment with only necessary non-secret values.
3. Resolve `cwd` from the workspace root using the existing directory walk rules. Keep the verified directory bound to process startup, including when a path component is concurrently replaced. A small child launcher can receive the open directory descriptor, change to it, and replace itself with the target program. The service process and turn-local `Workspace` retain their own directories.
4. Start a subprocess group, drain both output streams concurrently with bounded retained buffers, and use the existing asyncio lifecycle for timeout and cancellation. Escalate cleanup to a forced stop if the group fails to exit promptly. Render streams, truncation, exit code or signal, and timeout status as bounded JSON text inside the existing tool result. Keep command text and captured output out of INFO logs.

## Risks / Trade-offs

- Programs can act with the service user's filesystem and network permissions after startup → document the permission model next to the opt-in key.
- A descendant can outlive its parent or hold output pipes open → cover process-group cleanup and make the deadline apply to output collection as well as the child wait.
- Encoded output can be larger than captured bytes → enforce the final limit against serialized UTF-8 text.

## Migration Plan

An operator can enable the tool by setting `[workspace].exec_enabled = true` alongside the existing root and restarting the service. Disabling the option and restarting removes the tool from new turns.
