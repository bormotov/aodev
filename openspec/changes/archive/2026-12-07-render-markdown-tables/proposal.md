# Proposal

## Why

Agent replies routinely contain GitHub-flavored Markdown tables, for example change summaries with artifact/file/description columns. The shared WebUI renderer (`web/src/components/MarkdownText.tsx`) only parses CommonMark because it does not enable GFM, so an authored table collapses into one wrapped paragraph of pipe characters. The WebUI spec already promises that tables use the available content width, so the missing table rendering is a visible gap between the contract and the implementation.

## What Changes

- Enable GitHub-flavored Markdown in the shared `MarkdownText` renderer via `remark-gfm`, so assistant text, Skill bodies and install previews parse tables instead of literal pipe rows.
- Render tables inside a horizontal scroll container and style header cells, body cells and borders with the existing theme variables. Tables keep the available content width while running prose keeps its reading measure.
- Keep the existing safe-rendering policy: raw HTML stays rejected, remote images stay blocked, links keep opening in a new tab with `noopener noreferrer`, and unsafe link schemes stay sanitized.
- Accept the other standard GFM syntax that `remark-gfm` enables (strikethrough, autolinks, task lists) under the same safe policy. No new authoring surface is introduced for unsupported HTML.
- Cover the new behavior with WebUI unit tests for table structure, narrow-width overflow, and unsafe content inside tables; extend the deterministic screenshot fixture so tables are reviewed visually.

## Capabilities

### New Capabilities

- None.

### Modified Capabilities

- `webui`: agent Markdown now renders GFM tables and the other standard GFM extensions while preserving the safe-rendering policy; tables use the full content width and scroll horizontally when they exceed it.

## Impact

- `web/src/components/MarkdownText.tsx`: enable the GFM remark plugin.
- `web/src/style.css`: table container and cell styles, replacing the current `display: block` table workaround.
- `web/package.json`, `web/pnpm-lock.yaml`: add the `remark-gfm` runtime dependency (one line of justification: GFM table parsing is not part of CommonMark and has no standard-library or existing in-repo implementation).
- `web/src/features/chat/Transcript.test.tsx` and/or a new `MarkdownText` test: GFM and safety coverage.
- `web/scripts/web-shots.mjs`: optional transcript fixture text containing a table for visual review.
- No change to `api/`, `py/`, `rs/`, or conformance; message payloads already contain Markdown text.
