# Design

## Context

See `proposal.md` for motivation and the delta specs for required behavior. The existing sidebar is implemented by `web/src/features/sessions/Sessions.tsx`, with date grouping in `groupSessions.ts` and paginated project loading through `useProjects`. `GET /v1/sessions` already returns each session's `project_id`, so the contract needs no change. New chat already supports an optional project picker and posts `project_id`; it currently has no way to receive a preselection from navigation.

## Goals / Non-Goals

**Goals:**
- Make project membership the top-level organization of the session sidebar.
- Keep the sidebar usable while projects or sessions are still loading or fail.
- Preserve existing session row behavior, text filtering, paging, rename and delete.
- Make the per-project New chat action a real navigation destination so reload and Back work.

**Non-Goals:**
- Changing the HTTP contract, session storage, or project APIs.
- Server-side session search or true per-project pagination.
- Grouping by date in addition to project.
- Reworking the Projects page or project picker beyond what the prefilled route needs.

## Decisions

### Navigation state for project-preselected New chat

Use a new route variant `{ name: "new"; projectId?: string }` and the hash path `#/new/<project-id>`. Add a route-table entry after the exact `/new` matcher, backed by the existing `idAfter`/`decodeId` helpers. `routeHref` emits `#/new` when `projectId` is absent and the encoded path otherwise.

Alternatives considered:
- A query parameter (`#/new?project=...`) would require changing route normalization and query handling for one case.
- Component state or `localStorage` would not survive reload and would make Back behavior ambiguous.

The path form matches existing nested routes and keeps the route table declarative.

### Grouping helper and ordering

Keep the date bucket classifier in `groupSessions.ts` because `sessionFormat.ts` uses it for compact last-activity labels, but remove the old `groupSessions()` date-group builder. Add a project-grouping helper that accepts loaded sessions plus the loaded project records. Projects render in server order (ascending project ID, as returned by `listProjects`). Each project's sessions keep the order of the loaded session pages, which is already newest-updated first. Projectless sessions render in one final `No project` section. When projects are unavailable on the connection, render one flat newest-first list without a project heading.

Sessions whose `project_id` is not yet resolved (project pages still loading, or the project read failed) remain navigable in a fallback group keyed by that project ID. Once the project record arrives, the heading switches to the project name. This avoids hiding sessions behind a pending or failed metadata read.

Alternatives considered:
- Waiting for all project pages before showing any sessions would make the sidebar blank on a slow or failing project read.
- Dropping unresolved sessions would violate the requirement that loaded sessions remain navigable.

### Load all project pages, keep session paging

The sidebar auto-fetches remaining project pages until the project list is exhausted, mirroring how New chat already auto-fetches agent pages. This is required to show projects with no sessions and to order all groups consistently. The existing project "Load more" control disappears because there is no remaining manual project paging in this view. A failed later project page stops the auto-fetch and keeps the existing retry notice; already-loaded groups remain usable.

Session paging stays cursor-based. The single Load more action remains after the `No project` section. Later pages append sessions to their project groups; because server pages are already newest-first, appending preserves each group's order.

### New chat preselection resolution

`App` passes `route.projectId` to `NewChat` as an optional initial project. New chat initializes its existing `projectSelection` state from that value when the active workspace supports projects. It then walks further project pages until the requested project is found or the list ends, because the project picker's first page may not contain it. If the list finishes without the project, New chat clears the selection, leaves `No project` selected and keeps the form usable. A workspace change continues to clear the previous selection.

The existing project deletion path (`project_not_found`) remains unchanged: show the problem, refresh project choices and clear the rejected selection while retaining the agent.

### Sidebar action and accessibility

Each project heading renders its name and, when the agents capability is available, an icon link with a visible plus glyph and an accessible name such as `New session in <project name>`. The link targets the new route and closes the narrow-screen drawer through the existing navigation callback. Projects with no loaded sessions still render their heading and action. When agents are unavailable the action is omitted, consistent with the existing hidden New chat link.

Group headings are `<h3>` elements inside labelled `<section>` elements. Heading IDs are derived from the opaque project ID; the projectless section uses a fixed key. The plus link uses the existing icon-button styling and keeps a visible focus state.

### Filtering

The text filter continues to use `filterSessions` on loaded rows. With project grouping, a filter hides project sections that contain no matches. When the filter is clear, every loaded project appears even if empty. The existing "filtering is limited to loaded sessions" hint remains.

## Risks / Trade-offs

- **Many projects cause many project-page requests** → Requests are sequential only after the previous page resolves; project reads are cached by React Query and shared with New chat. The read is bounded by the number of project pages.
- **A deleted or foreign project ID appears on a loaded session** → The session stays in a fallback group keyed by its project ID instead of disappearing; navigating to it still works.
- **Project metadata failure makes headings technical** → Loaded sessions remain navigable and the existing retry restores names; the fallback group is temporary.
- **Grouping only loaded session pages can make a project look empty** → Empty project headings are intentional; Load more appends older sessions to the correct groups. The text-filter hint continues to state the loaded-only limitation.
- **Route change while New chat is already mounted** → An effect watches the route-supplied project and the workspace so the picker updates without relying on a remount.

## Migration Plan

No data or API migration. Deploy the WebUI build with the server as usual. Rolling back restores the previous WebUI and the date-grouped sidebar; no persisted state depends on the new route, and `#/new/<id>` simply becomes an unknown route in the older build.

## Open Questions

None.
