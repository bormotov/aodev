# Design

## Context

Board already separates ProjectBoardView from BoardTab while sharing card content and Run and Finish dialogs. OpenSpecTab currently serves both contexts with optional turn submission. The current WebUI guidelines prescribe the same OpenSpec flow in both places. A wider container alone still hides the change list during reading.

## Goals / Non-Goals

Make project reading efficient and preserve the conversation workflow. Document reusable design rules without introducing a universal view framework. Keep the existing OpenSpec scope, permissions, command semantics and update channels. Exclude editing, global specification browsing, diffs, Board integration and new session launch flows.

## Decisions

### Project view and Session view

Replace the shared-flow prescription in docs/ui-guidelines.md with this distinction and illustrate both pairs.

| Priority | Project view | Session view |
| --- | --- | --- |
| Primary activity | Browse and organize project resources independently | Work with agents in the open conversation |
| Space | Use the workspace for overview and detail together | Keep conversation space available and disclose details progressively |
| Navigation | Keep related items visible during reading | Move sequentially between list and item |
| Actions | Operate without a selected chat | Include actions targeting the current chat |
| Board | Parallel columns and shared cards | Stacked columns with Take into chat |
| OpenSpec | Grouped navigator and document | Compact drill-down and command buttons |

Choose context at the host boundary. Width changes layout within each context. Even a narrow project page stays independent of a session. Share data, status meanings, terminology, visual symbols, reusable content, forms and operation logic. Preserve resource identity across context-specific links and browser history. Test both contexts when shared behavior changes.

### Reading and navigation

Use separate compositions over shared OpenSpec queries, status rendering, refresh, safe Markdown, selection and clipboard helpers. Keep chat submission and session event handling in the panel. Avoid a single layout with growing conditional branches.

Use existing list-detail rules for pane sizing, keyboard separator, remembered width, independent scrolling and narrow stacking. Match main sidebar spacing, disclosure, hover and selection. Start both groups expanded. Keep a full name and creation date hint for truncated rows. Keep full archive keys separate from display names and active keys. Preserve active deep links and Back, local archive selection and explicit refresh. With no selection show a selection prompt, including an empty state when both groups are empty. Keep one group usable if the other fails.

Use the existing Tasks artifact for headings and nesting. Match read-only task state to the API by source line, including nonstandard checkbox markers. Avoid appending a second checklist. Preserve status, loading, error and skipped states. Scope overflow rules to the reader, allow prose to wrap anywhere and isolate wide tables and preformatted blocks in scrollable containers.

### Calendar dates throughout

Add optional nullable format date to created in active and archived summary shapes including embedded copies and the existing detail field. List reads already load metadata, so this avoids one request per row. Use a single Python date conversion for native YAML dates and validated ISO date strings. Reject timestamps and invalid calendar days. Handle invalid YAML date construction locally so a malformed change cannot prevent listing other changes. Keep modified_at as a timestamp.

Regenerate server and client models. Python uses datetime.date. JSON carries YYYY-MM-DD. Where TypeScript generation yields string, validate and narrow to a calendar-date type at the shared response boundary for every OpenSpec consumer. Derive transport types from the generated schema. Compare canonical values directly. JavaScript Date would introduce instant and timezone semantics. Tolerate omitted or malformed legacy values.

### Session controls

Use shared button primitives, localized title, accessible name and keyboard focus hints. Keep resource names as button content and artifact tabs as named selectors. Keep only the symbol visible for icon buttons, including commands. Preserve unavailable reasons and the turn indicator. Centralize the initial Material Symbols mapping for easy visual revision.

| Function | Symbol |
| --- | --- |
| Return | arrow_back |
| Refresh | refresh |
| Copy link | content_copy |
| Propose | add |
| Explore | explore |
| Continue | arrow_forward |
| Apply | play_arrow |
| Archive | archive |

## Risks / Trade-offs

- Similar archive labels can collide. Use the original API name as identity and expose it in the hint.
- Icons take time to learn. Provide titles and focus hints and retain textual names for assistive technology.
- A narrow viewport or wide document can push controls off screen. Exercise both views with long content and keyboard navigation.

## Migration Plan

Ship response schema and generated models with the server first, then the WebUI. Existing clients can ignore added fields. Older servers leave summary dates unknown. Rolling back either side needs no data migration or changes to OpenSpec files.
