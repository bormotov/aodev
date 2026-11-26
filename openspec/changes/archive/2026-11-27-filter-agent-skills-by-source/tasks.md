# Tasks

## 1. Agent Skill picker

- [x] 1.1 Add origin metadata and the compact source controls in `AgentForm`. Extend `Agents.test.tsx` to verify All on open, each source with same-name choices, Workspace across eligible workspaces, combined filters, and resetting by either All or deselecting the last active source.
- [x] 1.2 Keep attachment selection and unavailable-record recovery independent of filter state. Verify in Agent form tests that hidden selections are saved in order, legacy managed-only selection still works, and a filter-only change leaves attachment fields out of an unrelated edit.
- [x] 1.3 Keep the managed and disk pagination actions reachable and expose the contextual project next-page action when available. Verify that loading a later disk or project page with the filter active reveals matching Skills, including when the first page contains none.

## 2. Integrated verification

- [x] 2.1 Run the WebUI lint, tests, and build. Review the Agent form at narrow width in light and dark themes and verify keyboard focus, wrapping, and pressed states for the filter controls.
