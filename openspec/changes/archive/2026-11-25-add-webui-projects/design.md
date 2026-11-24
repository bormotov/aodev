# Design

## Context

See [the proposal](proposal.md) for the user problem. The WebUI already has generated types for workspace projects, session project IDs, and the contextual Skill catalog. `App.tsx` routes authenticated views through the shell. `Sessions.tsx` fetches paginated sessions, then applies text filtering and groups the loaded rows by local date. `NewChat.tsx` currently sends the agent ID. Agent settings and the Skills page read managed Skills and a disk catalog that the Python server builds at startup.

The server implements the project operations and the live `/skill-catalog` endpoint, with existing HTTP conformance coverage in `test_projects.py` and `test_skill_catalog.py`. The live catalog returns a project ID, current project name, and qualified reference for each project Skill. The startup disk catalog supplies source layout and relative paths. The live catalog does not expose those source details.

## Goals / Non-Goals

- Use the generated client and advertised capabilities as the boundary for browser features.
- Keep selections and paginated lookups scoped to the connected server and active workspace, and keep project lookup failures local to the affected controls.
- The implementation is confined to the WebUI. The proposal defines the product non-goals.

## Decisions

1. **Shared project queries in the authenticated shell.** Add `#/projects` to the shared route table. Use the existing page, form, problem notice, and confirmation patterns. Gate navigation and queries on `projects` plus a non-null `active_workspace_id`. Share project list and detail query definitions keyed by API base URL and workspace ID, with the project ID in the detail key. Give management an explicit Load more control and let pickers obtain subsequent pages as needed. A shared query avoids separate requests for the same page when the sidebar and a project-related screen are visible.
2. **Server validation and cache refresh.** Create via the workspace collection and edit via JSON merge patch. Omit unchanged fields and send `directory: null` when clearing the directory. Let the API validate paths and names. A confirmed delete relies on the server's `project_in_use` check, which covers sessions beyond the pages loaded in the browser. After successful writes, refresh the project collection and live Skill catalog for that workspace, and update or invalidate the affected detail entry. Name and directory edits then flow to every project selector, the conversation header, and the project Skill views. Keep form drafts and cached successful rows on request errors.
3. **An optional project on creation and a server-backed filter.** Submit `project_id` only when the user chooses a project. Scope the session sidebar query key by API base URL, workspace and selected project. Include the filter in each request for that result set and start pagination at the first page when selection changes. Local grouping by project would only cover the pages already loaded. Keep the existing date grouping and text filter inside each result set. Clear stale choices on workspace changes and recover from `project_not_found` by refreshing project choices and resetting the rejected selection. Resolve conversation labels from project detail by ID, so a session opened directly can show its project even if the list has never loaded that project. Keep project details independent of chat loading and composer state.
4. **Live project Skill metadata with existing catalog compatibility.** With `project-skill-catalog` and an active workspace, page the live catalog without a project selector so all registered projects in that workspace are discoverable. On the Skills page, show its project entries in a read-only Project Skills section and add Global labels to managed rows. Keep the existing Disk Skills browser and its source details. Identify its entries as startup metadata on servers with the live catalog, since that listing can include configured roots as well as older project data. Agent settings merge the live project choices with existing managed and eligible disk choices by qualified reference, preferring the live project name for a matching reference. Keep the existing scope checks, unresolved selections, and legacy attachment payload behavior. The project catalog pages, their errors, and retries are independent of the other Skill queries.

## Risks / Trade-offs

- A workspace or filter change can race an earlier response. Use workspace-scoped query keys and reset selections on context changes so a late response cannot supply choices or cursors in the new context.
- A project catalog can change between page requests. Forward its opaque cursor, deduplicate displayed entries by qualified reference, and refresh pages after project mutations. Restored attachment choices retain their saved reference and order if catalog metadata is missing.
- Extra sidebar controls can affect compact layouts. Follow the existing responsive and keyboard patterns and verify the sidebar's existing row density as well as the new drawer flow.

## Migration Plan

Deploy the WebUI against the existing API. Supported servers show the new controls after capability negotiation. Existing sessions retain their stored project association across WebUI releases, including a rollback to the previous frontend bundle.
