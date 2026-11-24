# Tasks

## 1. Project management

- [x] 1.1 Add workspace-scoped, typed queries for project pages and project details. Verify that cursors and workspace IDs reach the generated client, repeated IDs appear once, and disabled and changed workspace contexts suppress stale results.
- [x] 1.2 Add the Projects hash route, shell link, and project list. Test direct navigation and reload, unavailable capability handling with no project requests, and pagination with empty, failure, and retry states.
- [x] 1.3 Add create and edit forms with an optional workspace-relative directory. Verify request bodies for omitted fields and clearing a directory, cache refresh after success, and retained form values for invalid directories and duplicate names.
- [x] 1.4 Add named deletion confirmation. Verify cancellation sends no request, success refreshes the projects list, and `project_in_use` keeps the project visible with an explanation.

## 2. Sessions

- [x] 2.1 Add the optional New chat picker using the shared project list. Test selection from later pages, projectless requests, unsupported servers, workspace changes, and recovery from `project_not_found` without losing the agent choice.
- [x] 2.2 Show the current project name in the compact chat header using the stored project ID. Test a deep-linked session, a renamed project, lookup failure with a usable composer, and sessions with missing or null project IDs.
- [x] 2.3 Add the server-side project filter to the session sidebar. Verify the first and later requests carry the right project and cursor, late responses from a previous selection stay out of the new list, and clearing or losing a selection restores all sessions while leaving the open conversation intact.

## 3. Skill origins

- [x] 3.1 Add a workspace-scoped live Skill catalog query and connect project mutations to its refresh. Verify capability gating, opaque cursor forwarding, appropriate deduplication, and refreshed project labels and definitions after project edits or deletion.
- [x] 3.2 Label managed Skills as Global and show read-only registered project Skills using live project names. Test namesakes across origins, later project catalog pages, independent retry, and the existing disk browser's source details and fallback on older servers.
- [x] 3.3 Merge live project Skills into the Agent settings picker by qualified reference. Test eligible project Skills for global and workspace agents, identical names in different projects, live labels for duplicate references, stable attachment order, and legacy payloads and unresolved selections.

## 4. Integration

- [x] 4.1 Run `just web-lint`, `just web-test`, and `just web-build`. Exercise the narrow-screen Projects drawer and focus behavior, compact sidebar, and create-project-to-filtered-chat flow in Playwright with capability-aware API fixtures, since the default conformance server does not advertise projects.
