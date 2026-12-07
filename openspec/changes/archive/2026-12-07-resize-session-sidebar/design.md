# Design

## Context

See `proposal.md`. The shell already owns the sidebar width through the `--sidebar-width` CSS variable and persists its collapsed state in `localStorage`. The System backend list already implements the same interaction pattern with a focused `<hr role="separator">`, pointer capture, arrow-key steps, and Home/double-click reset. Reusing that pattern keeps behavior and accessibility consistent.

## Goals / Non-Goals

**Goals:**
- Add a draggable and keyboard-operable width separator.
- Keep the default, collapse, and narrow-drawer behavior intact.
- Persist only a local presentation preference.

**Non-Goals:**
- Changing the API, session data, or project data.
- Adding width controls to the narrow-screen drawer.
- Adding server-synced user preferences.

## Decisions

- Keep width state in `Shell` and apply it as an inline `--sidebar-width` value on the shell root. The existing CSS variable already controls the sidebar width.
- Store the preference under `aodev.sidebarWidth`, matching the existing `aodev.sidebar` collapse key. Invalid values fall back to 260; out-of-range values clamp to the nearest bound.
- Use a 220–420 CSS pixel range with 16-pixel keyboard steps and 64-pixel Shift steps. This keeps the default useful while preserving main-content space on wide screens.
- Render one `<hr className="sidebar-resizer">` between the navigation and main content. Use pointer capture for dragging and `aria-valuemin`/`aria-valuemax`/`aria-valuenow` for assistive technology.
- Hide the separator with CSS when the viewport uses the narrow drawer or the sidebar is collapsed. The stored width remains untouched.

## Risks / Trade-offs

- **A remembered width can crowd the content on a narrower desktop viewport** → The fixed maximum is bounded and the main content keeps the remaining flexible width.
- **Local storage can be blocked** → Reading and writing are guarded; the width still applies for the current session.
- **Pointer capture is unavailable in some test environments** → Call it through an optional method while keeping the drag contract.

## Migration Plan

No migration. Deploying the WebUI adds a local preference; rolling back ignores the key and restores the fixed 260-pixel default.

## Open Questions

None.
