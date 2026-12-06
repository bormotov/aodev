# Design

## Context

Workspace reads and navigation share `_walk`. Mutations use `_open_parent`, which can create directories, and launch constructs a full host path from the checked directory. Change plans resolve destinations under registered or configured roots. The Python runtime targets macOS and Linux and is pinned to Python 3.12.

## Goals / Non-Goals

**Goals**

- Share the rules for legal filesystem names while letting each caller identify its path argument and use its existing error surface.
- Preserve valid names verbatim and the existing workspace traversal, symlink, and authorization checks.

**Scope boundary**

- Validate explicit filesystem fields handled by a tool. Executable and argument paths inside `command` retain their current interpretation. Resource identifiers and qualified Skill references retain their own syntax. `pwd` supplies no path argument.

## Decisions

1. **Read limits in the destination context.** On Python's POSIX implementations, use `os.fpathconf` on an already-open parent directory for `PC_NAME_MAX` and use `os.fsencode` to measure bytes with the filesystem codec. Query `PC_PATH_MAX` in the context prescribed by the platform when an operation actually passes a full path, accounting for the terminator where required. A component walk only passes individual names and preserves reachability for deep directories. A later language implementation uses its own library interfaces for the same rules. [Python 3.12 OS interfaces](https://docs.python.org/3.12/library/os.html#os.fpathconf)
2. **Apply native name rules.** Use the language library's platform-aware checks for reserved names or characters where available. For current POSIX targets, validate that names encode for the filesystem and contain no NUL. Path parsing handles separators and dot components under the existing rules. Preserve whitespace, newlines and other legal characters. A generic character allowlist would change valid filenames.
3. **Check before mutation and at use.** Preflight a supplied path after validating its type and shape and before validating file contents. Reuse descriptor-relative, no-follow traversal for existing parents. For a missing suffix, apply the nearest existing parent's limits provisionally. Check again against the actual parent before opening or creating each component. Maintain directory identity and authorization checks for change plans and repeat naming checks during application. For a project whose workspace is itself proposed, use the resolved ancestor during submission and the materialized workspace at application.
4. **Keep errors actionable.** Reuse tool argument errors and the change-plan diagnostic envelope. Distinguish invalid character, unencodable name, reserved name, overlong component and overlong operation path when applicable. Include the argument, violation and known limit with its unit. For example, `Invalid filename in path: a component exceeds the filesystem limit of 255 bytes`. Map native filename and path errors on the relevant filesystem operations into the same form. Keep diagnostics bounded and omit the supplied path and its content.
5. **Defer unknown limits to the operation.** When a library cannot provide a finite applicable limit, proceed with the remaining checks and classify a native naming failure if the operation returns one. Keep other OS errors in their existing categories. A fixed fallback would create a new product limit.

## Risks / Trade-offs

- Mount boundaries and concurrent changes can invalidate preflight results. Keep checks and native error handling at the operation boundary. The existing recursive-creation semantics still cover folders created before an unrelated later I/O failure.
- Native errors can report a length failure without identifying its exact limit. Preserve the most specific supported diagnosis and include a numeric limit only when available.
- Staging files can fail because of internally generated names. Attribute naming diagnostics to the supplied argument only when the failure belongs to that argument. Exercise the final accepted boundary through the real write and create paths.

## Migration Plan

Ship the tool behavior with the server update. The same stored sessions and plans remain readable. Application checks the destination under the host rules in effect when a pending plan is applied. Deployment and rollback use the existing binary rollout.
