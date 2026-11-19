# Design

## Context

`Workspace` keeps the current directory per turn, resolves file parents through directory descriptors, and runs filesystem work in a worker thread. `edit` already stages replacements beside the target and shares a lock across turns for one workspace root. The CLI and regular HTTP server build registries through `build_tools`. The conformance server uses a dedicated registry.

## Goals / Non-Goals

- Keep mutations inside the configured workspace and serialize them across registries for that root.
- Keep both operations within the existing Python tool and HTTP inventory interfaces. Directory creation and binary file operations are outside this change.

## Decisions

1. **Grant file creation and writing together.** Load `write_enabled` alongside the current workspace settings and pass it through CLI, server inventory construction, and per-turn registration. A dedicated switch preserves the permission granted by existing `edit_enabled` configurations. Register both tools on the turn's existing `Workspace` instance so they see the same `cd` state as `read` and `edit`.
2. **Reuse the existing mutation infrastructure.** Reuse descriptor-relative parent traversal, the per-root lock, bounded reads, sanitized errors, and the cancellation signal used by `edit`. For `write`, resolve and open the leaf without following links, verify it is a regular UTF-8 file, and prepare the complete result as bytes. Both write modes use the staged replacement path with ordinary mode bits preserved and the existing pre-commit check for target changes. Direct append and truncate expose partial content if a write fails.
3. **Publish creation without replacing a destination.** Stage the new contents in an exclusively opened temporary sibling with private permissions (`0o600`, subject to the process umask). Once staging succeeds and cancellation is checked, publish by linking the staged file to the destination using the validated parent descriptor. The link operation fails atomically if the destination exists, including when another writer creates it during staging. Clean up the temporary name on success and failure. An exclusive open of the destination alone would expose the file before the text was fully written.
4. **Use the generic tool protocol.** Define strict argument schemas on the two tool specs and validate them through the existing invocation path. Register the usual built-in tool identities. `getInventory`, turn events, and transcript messages already carry arbitrary registered names, arguments, and results. The scripted backend pattern in `test_edit_integration.py` can exercise this through the regular HTTP runtime.

## Risks / Trade-offs

- Staging an append copies the full file. Reusing the 8 MiB mutation limit bounds the copy and matches the existing text replacement tool.
- The lock coordinates turns within one process. Existing-file writes also check the open file's identity and metadata before replacing the pathname to detect observed changes by other processes.
- Filesystems that reject hard-link creation cannot publish through this design. Surface a tool error and clean up staging on such volumes.

## Migration Plan

Deploy without a data migration. Operators opt in by setting `[workspace].write_enabled = true` for a configured root and restarting the relevant process. Disabling the flag and restarting withdraws the tools. Previously committed workspace files persist.
