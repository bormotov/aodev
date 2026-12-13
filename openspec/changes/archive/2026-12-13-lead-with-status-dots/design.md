# Design

## Context

`StatusDot` in `web/src/components/ui.tsx` supplies the color and visually hidden status text. The System navigation link, backend and integration rows, agent rows, readiness results, and sidebar notices for failed reads of projects, sessions, and pending plans already render it before their visible content. Chat places it after the backend menu. System configuration tabs render their own amber bullet after the tab label. The session row uses a separate amber CSS dot after the activity and message metadata.

The New chat project picker and the Projects page use text-only alerts for failed project reads. The session row's Plan pending and waiting-for-answer labels are also text.

## Goals / Non-Goals

Use a consistent leading position across the existing status presentations. Keep the auto-scroll state and backend menu as independent UI elements.

## Decisions

- Move the auto-scroll dot to the first child position in the composer controls. Keep its existing green and gray states and accessible text. Replacing the trailing dot's leading margin with spacing after the dot aligns it with the start of the controls. Keeping the dot outside the menu button preserves the button's existing accessible name and associates the status with auto-scroll.
- Move the System configuration bullet before the tab label and use logical spacing after the bullet. Keep the visually hidden change description with the tab. Retaining the tab's current bullet preserves its appearance and existing conditional display.
- Put the running dot before the session title inside the row heading and remove the separator that preceded its old metadata position. Include the running status in the link's accessible name while the dot is present. Keep title truncation and branch indentation working with the leading dot.
- Let markup define the leading order. A stylesheet-only reorder would leave the document order different from the rendered order. Use the current leading placements as reference checks.

## Risks / Trade-offs

- At narrow widths, check that the dot, backend button, and optional new-session checkbox remain visible and that the System tab bullet stays with its label.
- A nearby auto-scroll dot can be mistaken for a backend readiness indicator. Keep its separate markup and accessible description and exercise both scroll states with a fixed backend selection.
