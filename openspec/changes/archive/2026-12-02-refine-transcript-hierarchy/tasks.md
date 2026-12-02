# Tasks

## 1. Chronology and authors

- [x] 1.1 Represent live tool calls and results at their separate positions in the ordered draft, retaining their call association and source identities. Extend reducer tests for intervening steps, late or unmatched results, replay, and distinct authors sharing a step.
- [x] 1.2 Share the live and persisted transcript presentation and reconcile overlapping entries by message and call identity. Verify with chat tests that a named agent gets one heading across its steps, author changes start new headings, the user role is accessible without a visible heading, and history refresh preserves order without duplicates.

## 2. Inline activity

- [x] 2.1 Render independent disclosures for Thinking, each call, each result, and generation details. Add the agreed Lucide icons and trailing chevrons. Verify in transcript tests that disclosures start collapsed, open independently by keyboard, and retain full details and visible known failures.
- [x] 2.2 Add literal one-line previews and identify results whose matching calls are separated by intervening activity. Verify short commands, path arguments, plain text, builtin exec output and errors, ambiguous results, and unmatched results in the existing transcript tests.
- [x] 2.3 Keep structured questions and their outcomes directly in the document. Verify with the existing user-input tests that active cards remain actionable and resolved and cancelled cards stay in chronological history.

## 3. Document layout

- [x] 3.1 Replace role bands with the shared theme surface, preserve equal prose treatment and reading width, and indent activity with aligned call and result labels. Update the existing layout E2E checks for narrow and wide viewports, a visible chevron beside clipped previews, and readable contrast in blue, brown, and sand.
- [x] 3.2 Run WebUI lint, tests, build, and targeted browser checks. Compare a live tool turn and the reloaded conversation at desktop and mobile widths to verify the same hierarchy and legibility.
- [x] 3.3 Restore the distinct full-width user background within the shared document. Update layout checks to verify the band for optimistic and persisted user messages, the document background on agent activity, shared prose alignment, and readable contrast in blue, brown, and sand.

## 4. Compact activity controls

- [x] 4.1 Use icon-only Thinking and generation disclosures, preserve tool names and previews with distinct icons, and expose browser titles and accessible names. Pulse the active Thinking icon with CSS and respect reduced motion. Verify keyboard operation, live and persisted labels, and animation behavior in transcript and browser tests.
- [x] 4.2 Restore the Thinking chevron and show the actual reasoning on expansion. Skip whitespace-only reasoning and verify the rendered content and chevron in transcript and browser tests.
