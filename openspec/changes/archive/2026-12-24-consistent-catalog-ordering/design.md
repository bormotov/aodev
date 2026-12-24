# Design

## Context

Skills.tsx already sorts loaded entries per group. Agents.tsx merges several sources and also derives defaults and bulk choices from their original order. Integrations.tsx renders arrays in registration or insertion order. Existing ID cursors cannot advance by ID comparison through a name-ordered result.

## Goals / Non-Goals

Keep display order independent of domain state and support incremental loading. Avoid changes to stored associations, existing default queries, group definitions and non-directory lists. No sort controls or locale negotiation are required.

## Decisions

1. Extract the Skills comparator into a shared WebUI helper. Sort a copy after filtering and merging. Use the UI locale with numeric comparison and base sensitivity, then compare stable IDs ordinally. Use qualified references or source plus ID where identity spans catalogs. Keep original query arrays for defaults and submissions. Sorting the cache in place could change the first backend or the order of bulk assignments.
2. Keep complete collections such as native and MCP integrations, backends and model choices on the local display path. Server sorting adds no pagination benefit there and could change defaults for older consumers.
3. For paginated directories, gate the explicit order on the advertised capability. Include sort mode in query keys and restart pagination on mode or scope changes. Keep legacy queries for consumers that derive semantic order. Client-only sorting cannot put a late-page name on the first page.
4. Use a portable server comparison independent of machine locale. Scan folded strings left to right. Where both positions begin ASCII digits, compare significant digit counts and then digits, consuming equal runs together. Otherwise compare code points. Resolve equal results by ID. This avoids integer overflow and platform-specific database collations.
5. Keep the ID traversal intact. For name queries, sort eligible lightweight ID/name pairs using a shared Python comparison, locate the cursor's last ID in that sequence and hydrate only the requested page. Use the existing opaque ID format, reject missing anchors as validation errors for name queries and require callers to restart after changes. Restrict role references and project catalogs before sorting. Avoid loading every Skill body or fetching all pages in the browser.

## Risks / Trade-offs

- Locale differences can move accented or mixed-script names when another page arrives. The server guarantees a canonical traversal and the WebUI guarantees local order across loaded entries. Exact locale-specific page boundaries would require a shared collation contract.
- Name ordering costs a full metadata sort per request. Measure large directories before adding persistent indexes. Keep the existing cheap ID path.
- Renames can move entries across a cursor. Invalidate affected queries after mutations. Concurrent external edits have no snapshot guarantee.

## Migration Plan

Ship contract and conformance coverage first, then enable the server capability after all supported operations pass. Regenerate the client and enable gated requests. Older clients keep their current defaults. Removing the capability and refreshing server information restores the local-only path without a data migration.
