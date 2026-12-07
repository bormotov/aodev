# Tasks

## 1. Dependency and shared renderer foundation

- [x] 1.1 Add `js-yaml` and `@types/js-yaml` to `web/package.json`, update the pnpm lockfile, and verify `pnpm install` followed by `pnpm lint` succeeds in `web/`.
- [x] 1.2 Extract the safe ReactMarkdown components and remark plugins from `web/src/components/MarkdownText.tsx` into a reusable export, keeping assistant output identical, and verify the existing `MarkdownText` tests pass.
- [x] 1.3 Create `web/src/components/ToolResultContent.tsx` with format detection for JSON, YAML, Markdown and plain text plus a bounded parse and literal fallback, and add unit tests covering each detected format, malformed JSON/YAML, and ordinary text.

## 2. Structured expanded rendering

- [x] 2.1 Implement a recursive JSON/YAML tree with native `<details>` nodes, an open root, collapsed nested containers, scalar summaries, and cycle/depth guards, and add tests proving a nested node reveals its value when expanded.
- [x] 2.2 Implement fenced-code-aware Markdown heading sectioning that renders each section body through the shared safe renderer, and add tests proving collapsing a `##` heading hides its body and `###` subsections but not the parent `#` section, and that raw HTML, remote images and unsafe links stay blocked.
- [x] 2.3 Add styles for tree nodes, node summaries and Markdown section disclosures in `web/src/style.css`, and verify a long nested result scrolls locally without widening the page at a narrow viewport.

## 3. Exec summary and transcript integration

- [x] 3.1 Add `parseExecEnvelope` and `summarizeExecEnvelope` in `web/src/features/chat/Chat.tsx`, and add tests for `OK`, `EXIT(<code>)`, `SIGNAL(<n>)`, `TIMEOUT`, both-stream counts, `(empty)`, trailing-newline counting and whitespace-only streams.
- [x] 3.2 Replace the collapsed exec preview with the outcome-and-count label and render the expanded exec result as an outcome row plus `stdout`/`stderr` sections passed through `ToolResultContent`, and update `Transcript.test.tsx` expectations for the new labels.
- [x] 3.3 Route non-exec tool results through `ToolResultContent` and remove the unconditional JSON pretty-print, and add tests proving a JSON tool result renders a tree while plain text keeps its original line breaks and content.

## 4. Verification

- [x] 4.1 Run `just web-test`, `just web-lint` and `just web-build` and confirm all pass.
- [x] 4.2 Extend the `web/scripts/web-shots.mjs` conversation fixture with an exec result whose stdout is JSON when needed, run `just web-shots`, and review the conversation screenshots across palettes and themes for the new summary and tree.

## Workflow follow-up

- Archive the change after the WebUI review requirements are satisfied.
- Verify the archived `webui` spec contains the new requirements and the modified preview requirement.
