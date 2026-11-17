# Tasks

## 1. Inventory, tokens and primitives

- [x] 1.1 Write `docs/ui-guidelines.md` and link it from the WebUI section of `AGENTS.md`. Verify the guide covers information placement, typography, spacing, empty values, counts, activity, and when to use tooltips, popovers, details panels and System.
- [x] 1.2 Add the Lucide and Radix dependencies in `web/` with the purpose documented in the proposal. Verify `just web-install` accepts the committed lockfile.
- [x] 1.3 Define shared spacing, surfaces, type, reading measure and interactive states in `style.css`. Add or extend shared primitives for icon actions, menus, popovers, tooltips and confirmation. Verify accessible names, keyboard dismissal and focus return with the primitive tests.

## 2. Shell, navigation and session actions

- [x] 2.1 Update `Shell.tsx`, `Page.tsx` and their consumers to use one header, the compact sidebar and the existing content and footer regions. Update shell, page and routing tests for landmarks, route focus, startup, persisted collapse and drawer dismissal. Assert that System alone renders server metadata.
- [x] 2.2 Add shared local activity and count formatting and compact session links with a row overflow trigger, active state and running indicator. Cover the dash and accessible name, optional metadata, singular and plural counts, fixed-clock date boundaries, touch and keyboard visibility, filtering and paging.
- [x] 2.3 Add the inline conversation title editor, header metadata and overflow actions, clipboard interactions and Details popover. Use the existing PATCH operation and synchronize the header with loaded list pages. Cover both rename entry points, save and cancel, Details fields, copying and missing snapshot data.
- [x] 2.4 Route row and header deletion through shared confirmation and preserve failure and busy feedback. Update the lifecycle end-to-end test and cover both deletion paths, cancelled confirmation, active-route navigation and keyboard operation of menus, popovers and dialogs.

## 3. Composer and transcript

- [x] 3.1 Build the compact auto-growing composer and backend chip with the current turn API. Cover Enter, Shift+Enter, IME input, Send and Stop, draft and override retention on failure, and the override clearing after acceptance. Assert the next two POST bodies in a browser test to verify the override applies once.
- [x] 3.2 Reproduce fragmented replies using a deterministic multi-delta turn and compare live output, `model.responded`, and reloaded history. Fix the source the regression identifies and verify one text part on the normal assembly path and one paragraph before and after reload. Cover adjacent legacy text parts, authored paragraph breaks and reasoning boundaries.
- [x] 3.3 Expand the transcript area and constrain running prose through the shared measure. Verify full-width rows and space for code, rendered tables and tool output, narrow-screen overflow, and transcript auto-scroll within the content region while a reply grows.

## 4. Browser review and integration

- [x] 4.1 Add `just web-shots` with deterministic API fixtures, a fixed browser clock, locale and time zone, and stable names in an ignored output directory. Document the command in `docs/ui-guidelines.md` and `AGENTS.md`. Run it and inspect the eight images for conversation, empty chat, System and narrow viewports in both themes.
- [x] 4.2 Verify at 1280 × 800 that 14 complete rows fit, rows are at most 44 CSS pixels, the single page header is at most 48 CSS pixels, and the resting composer is one line plus padding. Run the authenticated accessibility scan and verify AA contrast for both themes, including compact controls and open overlays.
- [x] 4.3 Run `just web-lint`, `just web-test`, `just web-build`, `just web-e2e` and `just api-lint`. If the fragmentation fix touches Python, run `just py-lint` and `just py-test` as well. If it corrects an HTTP-observable defect, add an implementation-agnostic conformance regression and run the conformance suite.
