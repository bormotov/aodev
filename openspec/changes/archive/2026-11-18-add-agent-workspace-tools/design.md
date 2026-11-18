# Design

## Context

`composition.py` builds a registry for the server and independently builds another registry for the CLI loop. Both currently use `StubTool("echo")`. The CLI chat reuses a loop across multiple inputs, while the HTTP runner builds a loop per turn with a process-wide registry. The core loop already advertises tool specs, invokes tools through the registry and persists tool messages. Conformance mode supplies a dedicated backend and permissive registry.

## Goals / Non-Goals

**Goals**

- Share backend-aware registry construction across CLI and HTTP while keeping filesystem I/O in the server package.
- Allocate and dispose of working-directory state at the turn boundary, including cancellation and failures.

**Non-Goals**

- Shell execution, write tools, session-persistent working directories and per-request filesystem grants are outside the scope.
- The Rust runtime, WebUI and language-neutral HTTP schemas are outside the scope.

## Decisions

1. Load optional `[workspace].root` from the selected TOML using the existing config path resolution. Require an absolute existing directory, resolve the operator-selected root at startup and fail early on invalid configuration. Using the process's launch directory would make the files available to a model depend on how the service was started. Conformance mode retains its own deterministic registry.
2. Add one normal registry factory in server composition. Use `backend.capabilities.tool_mode` for selection. Create the registry once per turn and pass it into `AgentLoop` so both client dispatch and native callbacks see the same instances. The CLI graph can retain the selected backend, agent config and session ID and obtain a fresh loop for each input. The HTTP runner can use the same registry factory at its existing loop construction point. Keep explicit registry injection for conformance and tests. A shared mutable registry or a process-wide `chdir` would allow one turn's navigation to affect another.
3. Store the cwd as workspace-relative components and resolve each operation from the root using directory-relative opens with symlink following disabled on each component on macOS and Linux. Preserve the order of component checks so a symlink followed by `..` is still rejected. Verify file type on the descriptor, use nonblocking opens where a target could be a special file and close descriptors on every path. A path-only canonicalization check leaves a window in which filesystem changes can invalidate the checked path before it is opened. Run bounded synchronous filesystem work in a worker thread. Publish the new cwd in the turn coroutine only after `cd` succeeds. An in-flight worker can finish after cancellation and owns any descriptors it uses.
4. Use primitive `ToolSpec.parameters` schemas so native adapters can register the tools. Advertise `echo` with `text` and handle the stub backend's `raw` form at invocation. Keep validation in the tools because backends can return arguments outside the advertised schema. Reuse client `tool_error` and native error-text results. Implement case-sensitive literal search with standard-library text operations to give predictable behavior and avoid regex or shell semantics.
5. Put result and scan limits in the workspace adapter. Track bytes and entries per call, including data skipped during search or before a requested read range. Preserve line endings for `read`, define stable ordering before formatting listing and search results, escape filenames in listings and search so a filename containing a newline cannot be mistaken for a second entry, and reserve space for a UTF-8-safe truncation marker. Sanitize filesystem errors before they reach the loop.

## Risks / Trade-offs

- Large directories and long lines can consume significant time or context → enforce the spec's scan and output budgets inside the adapter.
- Workspace files may be included in inference prompts and stored as tool messages → document that the configured directory should contain only material the operator intends the model and the service's users to access.
- Plain-text results flow through existing event and persistence paths → cover tool call IDs, event ordering and stored results with deterministic backend tests.

## Migration Plan

Deployment can use the existing config and database. Adding the workspace key enables file tools for new turns in the relevant process. Removing it and restarting disables file tools. Tool results already stored in sessions remain readable by existing message tooling.
