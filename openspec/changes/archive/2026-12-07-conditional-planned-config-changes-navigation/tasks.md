# Tasks

## 1. Share applied-plan query state with navigation

- [x] 1.1 Reuse the reviewer-scoped applied-plan query in the authenticated shell and pass its loaded/nonempty state to navigation; verify unsupported capability still issues no enhanced plan requests.
- [x] 1.2 Update Shell so the top link is labeled `Planned config changes`, sits immediately before System, appears when records exist or the read is unresolved, and hides after a successful empty result; verify drawer and direct routes remain unchanged.

## 2. Cover navigation behavior

- [x] 2.1 Update shell and application tests for nonempty, empty, loading, error, capability-gated, label, and placement behavior; verify the focused WebUI test suite passes.
- [x] 2.2 Update the relevant WebUI end-to-end coverage for the renamed top navigation destination and verify the focused change-plan browser scenario passes.
