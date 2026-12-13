# Tasks

## 1. Session hierarchy

- [x] 1.1 Build the sidebar hierarchy from loaded session lineage and existing project groups. Verify with focused tests for mixed branch and delegation levels, stable ordering, duplicate IDs, missing or cross-project parents, and a parent arriving on a later page.
- [x] 1.2 Render indented nested lists in the desktop sidebar and drawer, including the projectless and ungrouped lists. Verify in component tests that each row links to its own session and retains its selected state, indicators, and applicable menu actions.

## 2. Recent and older sessions

- [x] 2.1 Derive project sections from elapsed time and visible tree activity. Use clock-controlled tests for both exact thresholds, boundary changes while open, selected older rows, and recent descendants with older ancestors and siblings.
- [x] 2.2 Add a project-scoped Older sessions action and retain the global cursor action. Verify with component tests that keyboard activation reveals the project's loaded rows, keeps focus in navigation, and preserves the reveal state as more pages arrive.
- [x] 2.3 Apply the existing text match across loaded rows of any age and include each match's ancestor path. Verify that search omits unmatched groups, finds hidden older rows, and restores each project's prior visibility when cleared.
- [x] 2.4 Update the sidebar layout coverage to exercise a project with at least 14 recent rows at 1280 × 800 and verify compact rows, usable indentation, and keyboard navigation at desktop and drawer widths.

## 3. Integration checks

- [x] 3.1 Run the WebUI lint and test suites and the relevant browser tests for sidebar layout, branching, and delegation. Verify that navigation still opens the selected session while the sidebar updates after paging and disclosure.
