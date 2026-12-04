# Tasks

## 1. Skill defaults in new drafts

- [x] 1.1 Update the Agent create form to use existing catalog hooks and consume applicable pages for Built-in, System, workspace, and project defaults. In `Agents.test.tsx`, verify qualified refs and legacy IDs, later pages, namesakes, duplicate refs across catalogs, and exclusions for unrelated workspaces.
- [x] 1.2 Reconcile automatic defaults on Global and Workspace scope changes while preserving manual Skill inclusions and exclusions by attachment identity. Verify scope round trips, a manual selection that becomes ineligible, and retries or delayed pages that arrive after a checkbox change.
- [x] 1.3 Add create-form feedback for pending and incomplete Skill defaults. Verify that save waits for required pending pages, failure retains the draft and permits retry or saving the shown selection, and an unrelated edit still omits attachment fields even if a query fails.

## 2. Integration defaults in new drafts

- [x] 2.1 Use the existing integration catalog to initialize create selections and preserve manual choices on scope changes and refresh. Verify that the create payload includes catalog IDs regardless of readiness before exclusions, that pending and failed catalog requests produce the specified save behavior, and that existing agents and capability-gated servers retain their edit behavior.

## 3. Bulk selection

- [x] 3.1 Add keyboard-operable Skill Select all and Clear buttons in create and edit. Verify selection across pages and filters, stable order, retry after a failed page, Clear with hidden or unavailable entries, and preservation of manual choices when a bulk request resolves late or the workspace changes.
- [x] 3.2 Add keyboard-operable integration Select all and Clear buttons in create and edit. Verify that they affect only integrations, clear unavailable saved selections explicitly, and preserve manual exclusions after later catalog updates.

## 4. WebUI integration checks

- [x] 4.1 Run `just web-test`, `just web-lint`, and `just web-build`. Verify Agent create and edit use the existing capability-gated payloads, the bulk buttons leave the source filters in place without submitting the form, and change proposal defaults retain their existing behavior.

## 5. Tool opt-in defaults

- [x] 5.1 Enable every memory tool and system information tools by default in new drafts when the server advertises them, while edit forms keep saved values. Update `Agents.test.tsx` and rerun the WebUI checks.
