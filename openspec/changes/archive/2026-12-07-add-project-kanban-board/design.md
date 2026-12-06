# Design

## Context

Projects already have a workspace-scoped HTTP collection, opaque identity, SQLite storage and an optional directory. The Projects screen uses a generated schema, React Query and hash routing. The runtime already offers built-in guides on demand for eligible tools. See proposal.md for the user problem.

## Goals / Non-Goals

Keep one domain workflow usable through storage, HTTP, agent tools and the WebUI. The MVP has no workflow editor, external synchronization, claim arbitration or assignee-based authorization.

## Decisions

1. **Store project-owned data in the session/project database.** Use a project-keyed board record with an enabled flag and child records for columns and cards. An absent board reads as disabled. Seed exactly three columns on first enable. Key their roles independently of editable labels. Project deletion cleans up dependent rows in the existing deletion transaction. Storing Markdown or JSON under a project directory would exclude directoryless projects and couple board identity to the filesystem.
2. **Keep transitions in core.** Define the two forward edges once, separately from display order. Project the edges onto stable column IDs for board reads. Store the initiating actor kind and ID for a take, using the HTTP viewer or the active agent from the session context. The taker is informational. For a retried creation, use a per-project creation identifier and return the original ID for the same payload. Reject reuse with different input.
3. **Stage internal delivery before public exposure.** Group 1 delivers internal models, async protocol and storage only. Group 2 begins with OpenAPI, shared schemas and black-box tests before any HTTP handler or tool is exposed. This keeps the requested core-first handoff and the repository's contract-first HTTP workflow compatible.
4. **Use existing project access boundaries.** Extend project read/update with an additive board-enabled field. Under the existing project detail path, expose board snapshot, individual card read, column label update, card creation and take/finish actions. Check the workspace/project pair, board state and card membership for each operation. A disabled board or foreign card returns an unavailable resource response. An unsupported move yields a conflict. Project settings remain accessible while disabled.
5. **Resolve Skills against live board data.** Bundle a general guide and three concise action guides using the existing on-demand mechanism. The general guide explains purpose and directs the agent to read the board tool's structured workflow as the project-specific part of the guide. The tool pairs current labels with the canonical allowed edges. Operation guides use the returned IDs. This avoids generating project Skill files on rename and supports projects without directories. Offer board tools from stored session scope and recheck enablement at call time.
6. **Use addressable project UI routes.** Extend the hash router with board and card routes containing encoded workspace, project and card IDs. Fetch by route on direct navigation. Key cached data by connection and resource scope, and refresh board state after a mutation. A link remains useful across renames, completion and re-enablement.

## Risks / Trade-offs

- Cached board data could stay visible after disablement. Clear board queries on disable or access failure and render the unavailable state on direct navigation.
- Clients may connect to an older server. Gate board controls and requests on the advertised capability, independently of the per-project switch.
- A retained creation identifier adds storage per card. It lets callers recover from a lost create response without treating matching titles as duplicates.

## Migration Plan

Use the next session database migration with the established verified prior-version backup. Upgrade existing projects with the effective board state disabled. Verify reopen and project deletion against the migrated database. For downgrade, stop the service and restore the pre-migration database with its matching binary, accounting for subsequent project and session writes. Deploy core/storage first, expose the capability with the complete API/runtime slice, then release the WebUI.
