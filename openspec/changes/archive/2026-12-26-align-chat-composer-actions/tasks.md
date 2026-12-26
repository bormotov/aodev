# Tasks

## 1. Composer layout

- [x] 1.1 Extend web/e2e/layout.spec.ts to measure the 0.75rem field gap, equal top edges and unchanged button dimensions at rest, after multiline input and after vertical resize. Confirm the current bottom alignment fails.
- [x] 1.2 Extend web/e2e/chat.spec.ts using a slow turn with and without branching. Compare field width, gap and primary button bounds at matching heights before, during and after the turn. Check that only Stop is accessible during the turn and that the two-button case catches the existing shift.
- [x] 1.3 Update web/src/features/chat/Chat.tsx and web/src/style.css to top-align the row, apply the field gap and size the action area by capability. Verify both geometry tests pass and group Stop all remains visible and operable in group chat tests.

## 2. Integration and visual review

- [x] 2.1 Run just web-lint, just web-test, just web-gen-check and just web-e2e. Confirm passing checks including focus restoration, branching and cancellation.
- [x] 2.2 Run just web-shots and inspect light and dark views at narrow and desktop widths. Check focused, expanded and waiting states in the browser for clear separation, stable placement and no clipping.

## 3. Composer icon follow-up

- [x] 3.1 Use Material Symbols for both stop actions, add text titles to all four action buttons, and verify the icons, titles, and cancellation behavior in browser tests.
