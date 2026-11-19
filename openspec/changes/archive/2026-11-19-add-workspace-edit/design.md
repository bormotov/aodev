# Design

## Context

`aodev_server.workspace` owns turn-local navigation and descriptor-relative filesystem access. `composition.build_tools` creates a new workspace view per turn. The regular server also builds a registry for `/v1/inventory`, while the conformance profile supplies its own registry. The existing OpenAPI objects already carry arbitrary tool names and arguments, call IDs, and text results.

## Goals / Non-Goals

Keep editing in the Python workspace adapter and use the existing tool execution, author assignment, and result flow. Each call commits one file within the configured workspace. Multi-file transactions and coordination with separate processes are outside the scope of this change.

## Decisions

1. **Use the existing composition path.** Read a strict boolean from the selected TOML and pass it through CLI, HTTP turn, and inventory composition. This keeps the registry and the advertised capabilities aligned while allowing an operator to enable editing independently of execution. Reuse the existing tool registry and workspace view so `edit` sees the same `cd` state as `read`. The conformance registry remains separate from filesystem access.
2. **Resolve the target through directory descriptors.** Reuse workspace component validation and no-follow opens. Retain the parent directory descriptor and open the leaf relative to it without following symlinks. Handle `..` via the validated ancestry instead of reopening the physical parent of a directory that may have moved. Verify the leaf is a regular file and check read/write access to the existing file before preparing its replacement. Sanitize errors that arise before a workspace-relative path is available.
3. **Match and replace exact bytes after UTF-8 validation.** Read in bounded chunks and reject invalid UTF-8 in the source or argument strings. Find the first occurrence and look for another starting one byte later so overlaps count. UTF-8 preserves exact literal matching without normalizing Unicode or line endings. Calculate the resulting byte length before allocating the replacement. Use the existing bounded output formatting for a short confirmation.
4. **Commit via atomic replacement in the same directory.** Stage the complete bytes in an exclusively created temporary sibling, apply ordinary permission bits, and close the file before an atomic descriptor-relative rename. This gives readers a complete old or new version and avoids partially written content on a write failure. Recheck the parent and leaf identity and the source file's change metadata before rename. Remove the temporary file on pre-commit failures. Preserve ordinary permissions and document that replacement creates a new inode, so other hard links continue to refer to the old inode and metadata beyond ordinary permissions is outside the promised behavior.
5. **Serialize edits across turns in the same process.** Use a shared lock per configured workspace root for the read, match, and commit sequence. A turn-local lock would leave concurrent HTTP turns unsynchronized. Run blocking work in a worker that owns the lock and descriptors through cleanup. If cancellation arrives before commit, signal the worker to abandon the edit at its commit check. Once the atomic rename completes, the edit is committed even if the turn has already been cancelled.

## Risks / Trade-offs

- External writers and directory moves can race the final verification. The runtime lock coordinates `edit` calls in the same process. Descriptor-relative operations, no-follow resolution, and pre-commit identity checks narrow the window for external changes, but portable rename does not provide compare-and-swap against an unrelated process. Document that operators control the workspace directory tree during edits.
- Rewriting the target takes disk space proportional to its new size. The size cap and temporary-file cleanup bound the work and preserve the original on a pre-commit write failure.

## Migration Plan

Set `[workspace].edit_enabled = true` alongside `[workspace].root` and restart to enable the tool. Disable the flag and restart to remove it from future turns. Rollback leaves successful file edits on disk. Existing configuration and stored transcripts require no migration.
