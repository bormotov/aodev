# Design

## Context

The current runtime aliases CALL_SECONDS to REQUEST_SECONDS (30). The MCP SDK session and HTTPX also have 30-second read limits. Blender MCP on this installation waits up to 120 seconds for a CLI subprocess and 300 seconds for its bridge. Discovery can succeed while the bridge is offline. The existing error matcher misses the actual connection message. The existing guide in docs is operator-facing and does not ensure the model sees a verification procedure.

## Goals / Non-Goals

Apply one operator-selected execution budget to every MCP transport. Keep setup fast and failures attributable. Give agents instructions through normal Skill loading. No changes to upstream limits, forced loading, automatic process supervision, permission grants, geometry engine or validation gate in aodev.

## Decisions

### Persist execution policy separately

Add an optional integer to the v1 create and patch schemas and expose the effective value in list and detail responses. Validate raw types before coercion. Distinguish missing PATCH fields from explicit null. Use the same revision and atomic write path as idle timeout. Store a checked integer on the MCP record. Show “Tool call timeout (seconds)” beside idle timeout with a note that upstream limits still apply. Follow the operator's choice of 330 seconds for every connection, covering the observed 300-second bridge wait plus overhead. A Blender-only override based on connection names would miss renamed profiles.

### Assign deadline ownership to the runtime

Snapshot the latest committed limit at dispatch after acquiring the lease. Use the runtime's monotonic timeout around tools/call. Override the SDK per-call read timeout with a small margin above the deadline so the runtime owns timeout classification. For Streamable HTTP use a read limit with the same headroom on the MCP transport, keeping setup, discovery, OAuth and teardown independently bounded. Preserve connect, pool and write protections. Avoid widening the shared REQUEST_SECONDS constant.

For timeout-only edits propagate the policy to cached connections and retire obsolete HTTP clients after outstanding work finishes, before the next call if necessary. Ensure already captured tools cannot continue using a stale read limit. Keep active calls exempt from idle expiry. Exercise cancellation, queued calls, shutdown and cached sessions. Discard uncertain connections, never replay submitted operations and preserve any state-loss notice.

### Classify failures without copying payloads

Recognize the installed server's "Cannot connect to Blender at", "Blender connection timed out at" and "Blender CLI timed out after" in the existing bounded explicit-error path. Map to fixed safe phrases. Do not interpolate host, port, remote exception text or arguments. Keep unrecognized content generic. Use actual transport auth_mode and protected credentials from the connection spec for disclosure decisions. The current branch looks for nested auth and environment in public transport settings. Preserve OAuth suppression and the existing redaction and length rules.

Report local deadline expiry separately with the configured duration. Reuse one correlated ERROR record per failure across cases with safe connection, alias and call identifiers. A returned timeout is an upstream failure even if aodev still has budget. Neither timeout proves an external modification stopped.

### Offer a built-in guide by callable tool identity

Package `using-blender` alongside `using-linear`. At turn composition use original MCP tool names from eligible contributions after access filtering. Display names, generated hashes and arbitrary description text are unreliable selectors. Use the existing automatic guide mechanism, configured roots, namesake precedence and role exclusions. Preserve operator instructions and saved attachments.

Teach read-only bridge checks, direct executable paths on macOS, CLI file requirements, explicit save destinations and authorized startup when needed. Prefer existing tools and the correct scene. Avoid launching a second bridge on an occupied port. Describe what to do when execution exceeds upstream limits or an invocation has uncertain effects.

For geometry tasks derive acceptance criteria first. Inspect the resulting mesh (evaluated geometry when modifiers matter), counts, face sizes, connectivity, dimensions and transforms as relevant. Reopen saved deliverables separately to avoid replacing live work. For a regular truncated icosahedron check 60 vertices, 90 edges, 32 faces, 12 pentagons and 20 hexagons, closed connectivity and equal edge lengths within stated tolerance. Report measured versus expected values and disclose missing checks. Avoid applying these counts to unrelated models.

## Risks / Trade-offs

- Longer default waits for stalled services → retain cancellation and document the 30-second per-connection override.
- Underlying clients may time out first → test a silent response beyond 30 seconds through real client layers and distinguish remote failures.
- A Skill is advisory → test discovery and content plus a reproducible Blender exercise with passing and failing meshes. Do not promise model compliance.

## Migration Plan

Use the next available ordered session database migration and verified backup procedure. Backfill 330 without changing credentials, catalog, revision, idle timeout or attached Skills. Verify upgrades on disposable databases. For rollback restore the matching pre-upgrade backup with older code. Deploy generated API types and UI together. Rebuild indexed documentation.
