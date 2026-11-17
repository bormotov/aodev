# Design

## Context

See [the proposal](proposal.md) for the motivation. `Shell.tsx` renders the global banner and responsive navigation, `Page.tsx` adds a second header and owns the scrolling content and footer, and `Sessions.tsx` owns list paging and both session mutations. `Chat.tsx` reads session detail and transcript data separately. System already has the server snapshot. The archived shell change defines the starting behaviors, and the new shell delta carries those requirements forward because the canonical shell spec is missing.

## Goals / Non-Goals

- Keep the existing route resolver, API client, query caching and SSE lifecycle while changing the authenticated layout and action placement.
- Share metadata formatting and interaction primitives across pages. Keep message captions, typed parts, tool grouping and markdown security behavior in their existing scope.

## Decisions

### Information and tokens

Write the inventory in `docs/ui-guidelines.md` first. The title is the primary session label in navigation and the conversation header. Activity and count are secondary in those contexts. Show participant names in the second row line and as header chips where the contract supplies them. Show the configured backend in the header, with the effective next-send backend in the composer. Details holds the session ID, created and updated timestamps, and the agent configuration snapshot, including its system prompt and maximum steps. The header menu provides direct access to copying the session ID. System remains the surface for server implementation, API version and capabilities. The System entry in the sidebar retains connection state. Existing message generation metadata stays within the transcript.

`Session.agent` is optional and contains `system_prompt`, `backend_id` and `max_steps`. The request filter `agent_id` cannot identify the participants in a returned session. The header and list therefore omit participant names today and the composer uses a generic placeholder such as “Message”. When the snapshot is missing, the chip can display “Session default” and send without an override. Backend IDs are shown in designated backend contexts because they are the labels supplied by the API. Document the dash as the visual fallback for a missing title and use a readable accessible name.

Define the 4px spacing grid, system font stack, 14px UI text, 15px message prose, 13px secondary text, 16px semibold headings and shared line heights in `style.css`. Use a system-themed base and raised surface, subdued borders and secondary color, and an accent for primary action, focus and selection. Use monospace for identifiers and code. Check WCAG AA contrast in both themes. Keep typography, control states and colors in shared tokens and copy in `strings.ts`. Document when to use a tooltip for a short supplement, a popover for conversation details, a details panel for larger content, and System for server data.

### Layout and interactions

Make the shared Page header the visible top of the main column. Place the narrow-screen drawer trigger within it. Keep the banner, navigation and main landmarks, skip link, optional footer and route focus behavior. Place the product mark, compact New chat link and desktop collapse control at the sidebar top. Use a fixed 260px expanded desktop width and keep the existing persisted collapse and overlay drawer. Size the list to show 14 complete rows in a fixture with one group at 1280 × 800, with rows at most 44px and the header at most 48px. Check narrow layouts and zoom separately for wrapping, truncation and access to every action.

Use normal route links and make the row overflow button a sibling of the link. Use keyboard focus, hover and touch media queries to reveal it as appropriate. Preserve paging and loaded-only filtering, including the existing title and ID matching. Keep IDs out of the rendered row text. Reuse `sessionGroup` for age buckets and use `Intl` for absolute timestamps, weekday labels and message counts. Sticky group labels belong to the existing sidebar scroll area. Tooltips expose full timestamps for pointer and keyboard users.

Keep the existing generated PATCH and DELETE calls. Put the inline editor in the conversation header and have the Rename menu item open it. Enter saves and Escape cancels. Update or invalidate the session detail and loaded list after a successful rename. Share confirmation and deletion behavior across the sidebar and header, including busy and failure feedback, and navigate out of a removed current session through the existing landing behavior. Restore focus to a sensible surviving control if deletion removes the trigger. Keep the session ID accessible through Details, the Copy action and a tooltip on the Copy action where it fits the menu interaction.

Use individually imported Lucide icons to keep the icon set consistent. Use Radix dropdown-menu, popover, tooltip and dialog primitives to share keyboard handling and focus management for the new interactions. Keep project styles and use the existing primitive components where possible. Give every icon-only button an accessible name and ensure a menu can hand focus to the editor, popover or confirmation dialog.

### Composer and transcript

Keep the composer in the Page footer. Size it from one to approximately eight lines, then allow internal scrolling. Preserve IME handling, whitespace validation, the in-flight send guard, draft text on errors and actual Stop outcomes. Store the backend override as local composer state and clear it on turn acceptance or navigation to another session. Keep it on a failed send so a retry can use the selected backend. Use the stored session backend as the default choice and leave the override out of the request when the default is selected.

Remove the fixed maximum width from transcript rows. Apply a `--measure` of 120ch to prose blocks, leaving remaining space for rendered code, tables and tool blocks. Give wide content local horizontal overflow on narrow viewports. Use spacing and a neutral surface for row separation. Keep the existing typed part order, safety rules, disclosure controls and generation metadata. Keep scrolling in `.page-content` and cover following a growing live reply.

`CompletionAccumulator` already coalesces consecutive deltas of the same type, and the draft reducer appends text within a step. The persisted renderer creates a Markdown tree for each text part, a confirmed split when a response contains adjacent text parts. Reproduce with a deterministic turn and inspect live deltas, the authoritative response and reloaded messages before changing assembly. Join adjacent display fragments without inserting whitespace, preserve explicit Markdown paragraph breaks and typed boundaries, and cover existing multipart history. Fix domain or persistence code only if the capture shows fragmentation originating there. Cover one assembled text part and one rendered paragraph in the normal flow.

### Review images

Add a dedicated Playwright screenshot command using deterministic contract fixtures and a fixed browser clock, locale and timezone. Reuse the production WebUI build and browser configuration where practical. Create conversation, empty chat, System and narrow-viewport captures in both color schemes. Write local review images to an ignored directory with stable filenames. The screenshots are review artifacts. Use browser assertions for objective layout bounds and accessibility.

## Risks / Trade-offs

- Long titles, large text and optional metadata compete for header space. Use truncation for display text with a way to read the full value and permit reflow outside the reference viewport.
- Menu handoffs, modal focus and an active link removed by deletion can lose keyboard focus. Test each path with keyboard input and check drawer focus restoration.
- Showing unavailability in the same visual space as known values can suggest data the API never supplied. Omit absent optional metadata and assert the empty cases with contract fixtures.

## Migration Plan

Ship the rebuilt WebUI with the existing API and storage format. Retain the existing route, credential and sidebar preference keys. Roll back by deploying the previous WebUI bundle if needed.
