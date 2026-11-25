# Design

## Context

System builds its tabs from the startup configuration snapshot and uses the same option editor across sections. The overview currently gets the memory implementation label from inventory. The Memory API already provides list, search, detail, soft delete, and statistics, including nullable location and byte size. Its contextual selectors determine recall eligibility and ranking. The SQLite adapter currently derives its file from the data directory independently of the session database.

## Goals / Non-Goals

**Goals**

- Reuse the existing configuration editor and Memory operations with a small additive HTTP extension for precise browsing.
- Keep database selection consistent across regular CLI and server startup.
- Keep the browser dependent on the HTTP contract and support older deployments through capability discovery.

**Non-Goals**

- Automatic database relocation, data copying, or live store switching.
- Changes to recall, entry formats, or the existing statistics and deletion contracts.

## Decisions

### Resolve the database location through managed configuration

Add `[memory] path` and `AODEV_MEMORY_PATH` to the existing configuration layers. The explicit path is absolute so the CLI and service can resolve it consistently when launched from different directories. Use the existing data-directory default when the setting is absent. Reuse the shared configuration option registry, provenance, ETag, pending state, and backups. This keeps configuration saves in the same flow as other System settings.

Use a shared path resolver for CLI and server. Check the proposed path during managed patch validation without creating or opening a database. Check the effective paths again before startup opens either database, including resolved symlinks and same-file detection for hard links. Preserve ordinary SQLite initialization for a new target and the existing stub profiles. Reject a staged alias to the session database resolved for the candidate configuration, including when the staged memory path is overridden. Normal file-open and permission errors surface at startup.

### Filter on the stored scope on the server

Extend the existing list and search operations with `scope_kind` and `scope_id`. Advertise `memory-scope-filter` only on implementations supporting the pair. Require `mode=all` without contextual selectors when the pair is provided. This keeps inspection independent of recall ranking and makes mismatched parameter combinations actionable. Use the existing scope kind and binding ID columns and add the exact-match predicate to both SQLite queries before ordering and limiting. That gives correct results even when newer or higher-ranked entries belong to another scope. Existing contextual queries and get-by-ID semantics continue to serve their current callers.

### Mount one Memory panel inside System

Use the shared option rows and edit dialog for the path. Use `getMemoryStats` for the running store size, counts, and last-write time, with its location as a fallback when configuration is unavailable. The running diagnostics stay tied to the currently open store while a path is pending. Reuse System Refresh and keep independent loading and error states for statistics and entry browsing.

Use a scope kind selector and a labelled opaque ID field. That keeps bindings inspectable even when their original workspace, project, agent, or user catalog is unavailable. Start with all live entries, page through the existing list cursor, and switch to bounded full-text results for nonblank searches. Reset pagination when filters or search change and discard stale responses. Fetch details by ID with `mode=all` and the current deletion visibility, and render entry text and metadata as inert text. After confirmed deletion, reload statistics and the active query, resetting pagination, and close or refresh the detail according to deletion visibility.

## Risks / Trade-offs

- A newly selected path can open an empty database. Explain this in the path editor and keep the pending location visible alongside diagnostics for the running database.
- The original `memory` capability provides browsing, search, and deletion but cannot guarantee exact filtering. Offer those operations when supported and show exact filtering as unavailable without `memory-scope-filter`.
- Full-text search has a result cap. Show the results as bounded and keep cursor navigation on the unsearched list.
- Path checks can only validate current filesystem state. Recheck aliasing and target shape at startup, using the effective session and memory paths.

## Migration Plan

Existing installations keep opening the same default memory database and need no schema or data migration. Staging a path edits only the managed configuration. At restart the runtime uses the selected database and leaves the prior file in place. To return to the previous database, reinstate its path or remove the override to select the default, then restart. Before downgrading, remove the new option or restore a compatible managed configuration and point the older runtime to its expected memory database location.
