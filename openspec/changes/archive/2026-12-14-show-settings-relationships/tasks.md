# Tasks

## 1. Shared presentation and UI policy

- [x] 1.1 Add the shared read-only list and UI strings. Test empty suppression, full counts, seven visible rows, accessible gray status dots only for archived or unavailable rows, and absence of interactive controls.
- [x] 1.2 Require both sides of configurable relationships and direct membership in docs/ui-guidelines.md. Add the map to docs/web-ui.md and a maintenance rule to web/AGENTS.md. Check that the map covers the seven new groups and existing affected chats.
- [x] 1.3 Implement on-demand collection reads using existing client conventions. Test pagination, duplicate IDs, unsupported capabilities, selection changes and failed pages without partial counts.

## 2. Settings integration

- [x] 2.1 Add executor parents to agent details. Test explicit self-selection, archived parents, removed selections and unchanged affected-chat behavior.
- [x] 2.2 Add selecting agents to backend and integration details. Test saved selections across pages, including an integration awaiting credentials and agents using the default model.
- [x] 2.3 Show direct agents and integrations separately in managed Skill settings. Test qualified references, legacy IDs, unavailable integrations and exclusion of indirect agents.
- [x] 2.4 Show project sessions and project Skills in project settings. Test older sessions, untitled sessions, scope filtering and independent read failures while editing.
- [x] 2.5 Add browser coverage for switching saved objects and reopening after a saved relationship change. Verify updated counts and no stale rows.

## 3. Integration checks

- [x] 3.1 Run just web-lint, just web-test, just web-gen-check and just web-e2e. Review just web-shots output for list readability at wide and narrow widths.
- [x] 3.2 Run just docs-memory and just docs-memory-check. Verify the indexed UI policy and map reflect the implemented groups.
