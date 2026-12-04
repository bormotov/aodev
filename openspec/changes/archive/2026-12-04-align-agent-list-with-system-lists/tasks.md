# Tasks

## 1. Catalog layout and list

- [x] 1.1 Reuse the Backends and Integrations pane layout and styles in Agents with its own resize preference, compact rows and a list-pane Create agent action. Extend `web/e2e/agents-layout.spec.ts` to check the populated list and active detail at desktop and narrow widths in both themes, independent width persistence and keyboard operation.
- [x] 1.2 Filter loaded agents by name and ID while keeping Load more available. Extend `Agents.test.tsx` to cover deduplication, distinct list states, a matching result on a later page and retry after a failed page.

## 2. Selection and agent management

- [x] 2.1 Wire the typed agent detail route through the existing Agents capability gate and shell. Resolve details through loaded records or an individual read scoped to the current workspace. Extend route, shell and Agents tests for links, later-page details, missing and unsupported agents, retry and workspace changes. Check selection restoration on browser Back, Forward and reload in the Agents browser test.
- [x] 2.2 Mount the existing create and edit forms in the detail pane and reconcile the saved agent with the list and detail queries. Keep archive confirmation and display archived records read-only. Extend Agents tests for selection while filtering, successful create and edit, failed-save draft retention, archive success and failure, and the affected-chat summary.

## 3. Integration verification

- [x] 3.1 Run `just web-lint`, `just web-test` and `just web-e2e`. Review the Agents screenshots in both themes and verify that the neighboring Backends and Integrations layouts and the New chat picker retain their behavior.
