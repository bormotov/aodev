# Proposal

## Why

Exec results currently summarize a run with the first meaningful stdout line or a bare exit/signal/timeout outcome, so a successful run with no stdout shows nothing and a run with output hides how much stdout and stderr it produced. Expanded results always fall back to a raw `<pre>` block, so structured stdout such as the JSON emitted by `openspec ... --json` is hard to scan. The transcript needs a compact, informative collapsed summary and readable structured rendering when opened.

## What Changes

- Change the collapsed exec result label to a status/count line:
  - `OK` when `exit_code=0`.
  - `EXIT(<exit_code>)` when the exit code is nonzero.
  - Append comma-separated `stdout: <line count>` and `stderr: <line count>` for streams that produced lines.
  - Append `(empty)` when the run produced no stdout and no stderr lines, matching the wording already used inside the expanded details.
- Keep timeout and signal outcomes visible in the collapsed summary without losing the new counts (for example `EXIT(143), stderr: 2` and a timeout/signal marker).
- Render expanded tool results by detected content type instead of a single raw `<pre>`:
  - JSON values render as an interactive tree with collapsible nodes.
  - YAML documents render as an interactive tree with collapsible nodes.
  - Markdown renders through the existing safe Markdown policy, with collapsible heading sections.
  - Plain text remains literal text.
- Apply the rich expanded rendering to exec `stdout`/`stderr` streams and to every other tool result, so the same content is treated consistently.
- Add a YAML parser dependency to the WebUI and keep the raw result available when detection or parsing fails.

## Capabilities

### New Capabilities

_None._

### Modified Capabilities

- `webui`: transcript tool activity previews and expanded tool result rendering.

## Impact

- `web/src/features/chat/Chat.tsx` (exec summary parsing, tool result rendering).
- New shared rich-content renderer under `web/src/components/` plus styles in `web/src/style.css`.
- Web unit tests in `web/src/features/chat/Transcript.test.tsx` and renderer tests.
- `web/package.json` / `pnpm-lock.yaml`: add `js-yaml` and `@types/js-yaml`.
- `just web-shots` conversation fixture may need a structured tool result if it does not already include one.
- No HTTP API or `py/`/`rs/` changes; the contract and server output stay unchanged.
