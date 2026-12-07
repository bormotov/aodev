# Tasks

## 1. Route and New chat preselection

- [x] 1.1 Extend the shared route model with `{ name: "new"; projectId?: string }`, add an `#/new/<project-id>` matcher after the exact `#/new` matcher, and update `routeHref`; verify `routes.test.ts` covers the plain route, a valid project ID, an invalid ID falling through to not-found, and the generated href.
- [x] 1.2 Pass the resolved project ID from `App.tsx` into `NewChat` as an optional initial project and verify the WebUI typecheck accepts every existing `{ name: "new" }` call site.
- [x] 1.3 Initialize New chat's existing project selection from the route, keep it in sync when the route or workspace changes, walk later project pages until the requested project resolves, and fall back to `No project` when the list ends without it; verify `NewChat.test.tsx` covers an initial selection, a project on a later page, an absent project, and a workspace change.
- [x] 1.4 Add the user-facing strings for the project-preselected New chat flow and verify `web-lint` reports no unused or missing copy.

## 2. Sidebar project grouping

- [x] 2.1 Add a project-grouping helper that keeps projects in server order, includes projects with no sessions, preserves loaded session order inside each group, places unresolved project IDs in fallback groups and projectless sessions last, and hides empty groups while a text filter is active; verify new unit tests cover ordering, empty projects, fallback groups and filtering.
- [x] 2.2 Remove the sidebar project filter and project-scoped session request, query all sessions for the active workspace, and auto-fetch remaining project pages until the list is exhausted; verify `Sessions.test.tsx` shows that session requests no longer send `project_id`, later project pages are requested, and a project read failure keeps loaded sessions usable with retry.
- [x] 2.3 Render one section per project with a heading and a plus-icon New chat link to `#/new/<project-id>`, a final `No project` section, and a flat list fallback when projects are unsupported; hide the plus action when agents are unavailable; verify component tests cover group headings, empty-project headings, the link href and accessible name, projectless placement, and the unsupported-projects fallback.
- [x] 2.4 Keep the single session Load more action after the grouped sections and verify later pages append rows to their project groups while the current conversation stays selected.
- [x] 2.5 Add sidebar styles for project heading rows, the plus-icon link, the projectless section and the flat fallback, and verify `web-lint`, component tests and a built UI render with visible keyboard focus.
- [x] 2.6 Update `AGENTS.md` and `docs/ui-guidelines.md` to describe project-grouped sessions, the per-project New chat action and the remaining date-based last-activity labels instead of date grouping; verify both documents name the new route/helper and no longer claim the sidebar groups by date.
- [x] 2.7 Refresh the deterministic screenshot fixtures so at least one subject exercises the project-grouped sidebar with an empty project and a projectless session; run `just web-shots` and inspect the generated images.

## 3. Integration verification

- [x] 3.1 Run `just web-gen-check` and confirm the unchanged API contract still generates matching types.
- [x] 3.2 Run `just web-test`, `just web-lint` and `just web-build`; verify all pass.
- [x] 3.3 Run the relevant Playwright layout/session coverage (or `just web-e2e` when the local authenticated stack is available) and update any fixed sidebar-order or filter assumptions.
