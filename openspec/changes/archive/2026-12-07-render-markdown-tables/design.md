# Design

## Context

See `proposal.md` for motivation. `web/src/components/MarkdownText.tsx` is the single safe Markdown renderer for assistant prose, session Skill bodies and Skill install previews. It wraps `react-markdown@10.1.0` with `skipHtml`, a dropped `img`, a hardened `a` override and the default URL transform. The unified 11 pipeline is already present transitively (`remark-parse@11`, `remark-rehype@11.1.2`), but no GFM plugin is registered, so pipe tables never become table nodes.

`web/src/style.css` already exempts `.transcript table` from the prose measure with `display: block; overflow-x: auto`, and the `webui` spec already requires tables to use the available content width. Those rules never take effect because no table elements are produced. `web/scripts/web-shots.mjs` supplies the deterministic conversation fixture used for visual review.

## Goals / Non-Goals

**Goals:**

- Parse GFM tables in every surface that uses `MarkdownText`.
- Render tables with the existing palette and theme variables, full available content width and local horizontal overflow at narrow widths.
- Keep the current safe Markdown policy for all newly parsed GFM constructs.
- Cover the behavior with focused WebUI unit tests and include a table in the deterministic visual review fixture.

**Non-Goals:**

- No API, server, Python, Rust or CLI changes; message payloads stay Markdown text.
- No raw HTML, math, footnotes, syntax highlighting or custom table authoring beyond standard GFM.
- No change to the prose reading measure, transcript layout, scrolling container or Skill storage behavior.

## Decisions

### Use `remark-gfm` in the shared renderer

Add `remark-gfm@^4` to `web/package.json` and pass `remarkPlugins={[remarkGfm]}` to the single `ReactMarkdown` instance in `MarkdownText`. It is the official unified 11 plugin and matches the installed `react-markdown` major.

Alternatives considered: a hand-rolled table parser (large, divergent from GFM), switching to `marked` or `markdown-it` (replaces the renderer and every safety override), or leaving tables literal (keeps the spec gap). Enabling GFM also activates strikethrough, autolinks and task lists; the delta spec makes that behavior explicit rather than incidental.

### Wrap tables in a scroll container instead of making the table a block

Override the `table` component to render `<div className="markdown-table"><table>…</table></div>`, and replace the current `.transcript table { display: block; overflow-x: auto }` rule with wrapper-based overflow. Wrapping only the table preserves native table layout and column alignment, confines overflow to the transcript block, and avoids changing `MarkdownText`'s fragment structure, which transcript spacing rules depend on.

Alternatives considered: keep `display: block` on the table (makes the table a block box, couples overflow to table display and can distort layout); add a wrapper element around the whole renderer (changes `.transcript-block > :first-child` spacing and existing selectors); use CSS `overflow` on a table cell (no reliable horizontal scrolling).

### Table presentation

- `.markdown-table`: `max-width: 100%`, `overflow-x: auto`, block margins; a focusable scroll region only when needed is optional and would need keyboard affordance, so the container stays non-focusable and native touch/trackpad scrolling applies.
- `table`: `border-collapse: collapse`, `width: 100%`, `min-width: max-content` so narrow tables use the available width while wide tables scroll instead of squashing columns.
- Cells: `padding: var(--space-1) var(--space-3)`, `1px solid var(--border)` borders, `text-align: start`, `overflow-wrap: anywhere` for long identifiers.
- Header cells: `font-weight: var(--weight-title)` and a palette-adaptive `color-mix(in srgb, var(--chat-ink) 6%, transparent)` background; body cells inherit the surrounding text color.

These tokens are defined on `:root` for every palette and theme, so the same styles work in transcripts, Skill bodies and install previews without transcript-specific duplication.

### Keep the safety boundary unchanged

`skipHtml`, the dropped `img` override, the `a` override with `target="_blank" rel="noopener noreferrer"` and the default URL transform stay in place. Add an `input` override that renders only a disabled checkbox so GFM task lists cannot become interactive even if a future parser change passes other attributes. Tests assert the policy inside table cells and other GFM constructs.

### Tests and visual review

- New `web/src/components/MarkdownText.test.tsx`: table structure and wrapper, literal pipes absent, strikethrough, autolink attributes, disabled task-list checkbox, and unsafe content in a table cell.
- Extend `web/src/features/chat/Transcript.test.tsx` with one assistant-table case to guard the transcript integration.
- Add a compact table to the assistant message in `web/scripts/web-shots.mjs` so `just web-shots` reviews the result in all palettes and themes.
- No conformance or e2e change: the HTTP contract and stored payloads are unaffected.

## Risks / Trade-offs

- Enabling GFM also changes rendering of `~~text~~`, bare URLs and `- [ ]` lists in every Markdown surface → Documented in the delta spec and covered by unit tests; review screenshots catch visual regressions.
- A wide table can overflow the page if the wrapper is misconfigured → `.markdown-table` owns `max-width: 100%` and `overflow-x: auto`; the table itself never exceeds the wrapper.
- Long unbroken identifiers in cells can make a table unnecessarily wide → `overflow-wrap: anywhere` on cells keeps them readable; remaining excess scrolls locally.
- Task-list inputs could become interactive → Disabled-only `input` override plus a unit test.
- A new runtime dependency adds supply-chain and bundle cost → `remark-gfm` is the standard plugin already adjacent to the installed unified stack; pin `^4` and commit the updated lockfile.

## Migration Plan

Frontend-only change. Ship with the next WebUI build; stored messages and Skill bodies need no migration and render under the new parser immediately. Rollback is a commit revert plus lockfile restore; no data changes to undo.

## Open Questions

None.
