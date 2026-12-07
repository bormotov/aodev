# Design

## Context

See `proposal.md` for motivation and `specs/webui/spec.md` for the required behavior. The current transcript renders every tool result through one `<pre>` block, pretty-printing JSON when `JSON.parse` succeeds. Exec results arrive as a server-produced text envelope (`exit_code=`, optional `signal=`/`timeout=`, then `stdout:` and `stderr:` sections whose empty streams are the literal `(empty)`). The collapsed label is built from the first meaningful stdout line.

The WebUI already has a safe Markdown renderer (`MarkdownText`), native `<details>`-based transcript disclosures, and Biome/Vitest checks. `js-yaml` is not currently a dependency.

## Goals / Non-Goals

**Goals:**
- Replace the exec collapsed preview with the outcome-and-count summary defined by the spec.
- Render expanded structured content (JSON, YAML, Markdown) without changing stored results or the HTTP contract.
- Keep keyboard access, safe Markdown behavior, and fallback to literal text.

**Non-Goals:**
- Changing the server's exec envelope format, the API contract, or `py/`/`rs/` code.
- Adding a syntax-highlighting engine or a full editor.
- Autodetecting YAML/JSON inside arbitrary prose or inside fenced code blocks of Markdown results.
- Persisting user collapse preferences across reloads.

## Decisions

### Parse the exec envelope once per result
Add `parseExecEnvelope(result)` in `Chat.tsx` returning `{ exitCode, signal, timedOut, stdout, stderr } | null`. It recognizes the envelope only when the first line starts with `exit_code=`, splits on the `stdout:`/`stderr:` section markers, maps the literal `(empty)` to an empty string, and stops the stderr section before any trailing envelope truncation marker. `summarizeExecEnvelope` then builds the label and `ExecResultDetails` builds the expanded view, so both use one parse.

Alternatives considered: counting lines from the raw label preview (loses boundaries when stdout contains `stderr:` text) and keeping two parsers (drift risk).

Outcome tokens: `OK` for `exit_code=0`; `EXIT(<code>)` for a nonzero non-negative code; `SIGNAL(<n>)` when `signal=` is present; `TIMEOUT` when `timeout=` is present. Signal/timeout take precedence over a missing exit code.

Line counting: split each stream on `\n`, drop one trailing empty element caused by a final newline, and treat an empty or whitespace-only stream as zero lines. This keeps `(empty)` consistent for both a literal `(empty)` sentinel and blank output.

Assumption recorded for the request: the tool name stays as the label prefix (`exec: OK, stdout: 2`), matching the existing transcript convention that every activity row names its tool. The comma-separated summary follows it.

### Render expanded tool content through a shared detector
Add a `ToolResultContent` component under `web/src/components/` that takes raw text and renders one of:
- JSON tree when the trimmed text starts with `{` or `[` and `JSON.parse` succeeds.
- YAML tree when the text is not JSON, is at most a bounded size (256 KiB), `yaml.load(text, { schema: yaml.JSON_SCHEMA })` succeeds, and the value is an object or array. `JSON_SCHEMA` avoids custom tags; the value check prevents ordinary prose from rendering as a one-line scalar tree.
- Markdown when a conservative marker scan finds a heading, fenced code block, list, table, link, or emphasis, and the text is not structured.
- Literal `<pre>` text otherwise, or when parsing throws.

`TranscriptToolResult` uses the parsed exec envelope to render a compact outcome row plus labelled `stdout`/`stderr` sections, each passed through `ToolResultContent`. Non-exec results pass their whole text through it. This satisfies both exec-stream and all-tool-result rendering with one component.

Alternatives considered: always rendering Markdown (mangles paths and plain logs), parsing JSON only (misses YAML), and a third-party JSON viewer (heavier than the required behavior).

### Use native `<details>` for collapsible levels
Both trees and Markdown sections use `<details>`/`<summary>`, matching the transcript's existing accessible disclosure pattern. Tree nodes render key/index and a scalar preview in the summary; container children mount only inside the open node. The root node is open by default and nested containers start collapsed, so a user reveals one level at a time. Markdown sections start open to avoid hiding content that is visible today; collapsing a heading hides its body and lower-level subsections. A per-branch `WeakSet` and depth cap guard against cyclic aliases from YAML.

Alternatives considered: controlled React state for every node (more code, no native keyboard behavior) and `aria-expanded` buttons (duplicates what `<details>` already provides).

### Keep Markdown safe and shared
Extract the existing ReactMarkdown `components`/`remarkPlugins` policy from `MarkdownText` and reuse it for tool Markdown. Heading sectioning is a pre-pass over lines that tracks fenced code blocks, builds a heading tree, and renders each section's non-heading body with the shared safe renderer. The assistant prose path keeps its current renderer and output.

### Add `js-yaml` deliberately
Add `js-yaml` and `@types/js-yaml` to `web/package.json` (pnpm lockfile update) for YAML parsing only. It is the standard small parser, matches the repo's TypeScript setup, and avoids writing a partial YAML parser. Input size is bounded before parsing and parse failures fall back to text.

## Risks / Trade-offs

- **False-positive YAML detection** → require a parsed object/array, not a scalar, and exclude content that already parses as JSON.
- **Large or deeply nested documents can render slowly** → bound parse input, collapse nested nodes by default, cap render depth, and guard cycles.
- **Markdown detection can miss valid Markdown or catch plain text** → use a conservative marker list; unmatched content stays literal, which is always readable.
- **Exec envelope text inside stdout could look like a section marker** → parse from the first `stderr:` after `stdout:` and only when the first line is `exit_code=`; keep the raw result available on failure.
- **Line counts can differ from user expectations for whitespace-only output** → document and test the trailing-newline/blank rule in the spec scenarios.

## Migration Plan

No data or API migration. The change ships with the WebUI build; rollback is reverting the WebUI commit and the dependency addition. Existing stored transcripts render through the new detector on load, so no backfill is needed.
