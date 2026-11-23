# Tasks

## 1. Navigation and Skill queries

- [x] 1.1 Add the Skills route to routes.ts, App routing, and capability-gated sidebar navigation with unavailable handling. Verify route round trips, reload, focus, drawer closing, and absence of Skill requests on unsupported servers through route and shell tests. Update AGENTS.md with the route and capability behavior.
- [x] 1.2 Add shared paginated Skill queries and selected-ID metadata resolution using generated API types. Verify tests cover multiple pages, duplicate-row prevention, retries, and selected IDs outside the loaded pages.

## 2. Skills management

- [x] 2.1 Implement the Skills list and labelled create/edit form with name, description, and Markdown body, mutation pending states, retained drafts, and API problem feedback. Verify component tests cover successful saves, empty bodies, validation/name conflicts, and preservation of project_label through patch omission. Update docs/ui-guidelines.md with Skill information placement.
- [x] 2.2 Add confirmed deletion with cancel-first focus, pending-state protection, successful list refresh, and skill_in_use feedback. Verify tests cover cancellation without a request, rejected deletion preserving the row, successful deletion, and focus recovery.

## 3. Agent attachments

- [x] 3.1 Add labelled Skill multiple selection to Agent create/edit forms, initialized from saved IDs and retaining order across pages and metadata resolution. Verify Agent tests cover selection across pages, selected IDs on unloaded pages, unchanged patch omission, and explicit detach-all with an empty array.
- [x] 3.2 Handle missing selected Skills and loading failures without losing draft settings or attachments, and gate the controls by capability. Verify tests cover refresh, explicit removal of a missing ID, skill_not_found on save, unrelated edits during failure, and archived agents.

## 4. Captured Skill display

- [x] 4.1 Extract the existing safe Markdown renderer for shared use and add captured Skill names, descriptions, and collapsible bodies to conversation Details. Verify Chat and rendering tests cover immutable captured values after live edits/deletion, empty versus unavailable captures, unsafe content, and absence of live Skill lookups.
- [x] 4.2 Apply shared styling and strings for bounded body disclosure, accessible labels, and narrow layouts. Verify keyboard operation and light/dark presentation with component and browser fixtures containing long Markdown instructions.

## 5. Workflow and visual verification

- [x] 5.1 Add a Playwright workflow that creates a Skill, attaches it to an agent, starts a session, edits the Skill, detaches it, and verifies the original session capture. Verify deletion conflicts, successful detached deletion, and navigation at desktop and narrow widths.
- [x] 5.2 Extend deterministic screenshot fixtures for Skills management, Agent selection, and captured Skill bodies. Run and inspect the new review images in both themes and the established just web-shots set, verifying focus states, wrapping, density, and palette consistency.
- [x] 5.3 Run just web-gen-check, just web-lint, just web-test, just web-build, and relevant Playwright checks. Verify every delta scenario is covered and generated API types remain current.
