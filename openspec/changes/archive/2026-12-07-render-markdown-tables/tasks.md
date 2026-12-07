# Tasks

## 1. Enable GFM in the shared renderer

- [x] 1.1 Add `remark-gfm@^4` to `web/package.json` and refresh `web/pnpm-lock.yaml`; verify with `just web-install` and confirm `remark-gfm` appears in the lockfile.
- [x] 1.2 Register `remarkGfm` in `web/src/components/MarkdownText.tsx` and add the disabled-only task-list `input` override from the design; verify existing suites still pass with `just web-test`.
- [x] 1.3 Add `web/src/components/MarkdownText.test.tsx` covering table structure and the `.markdown-table` wrapper, absence of literal pipe prose, strikethrough, autolink `target`/`rel`, a disabled task-list checkbox, and raw HTML, remote image and `javascript:` content inside a table cell; verify the file's tests pass.
- [x] 1.4 Extend `web/src/features/chat/Transcript.test.tsx` with an assistant reply containing a GFM table and assert the transcript renders `table`, header and body cells; verify the targeted test passes.

## 2. Table presentation and visual review

- [x] 2.1 Add the `table` wrapper override and `.markdown-table` styles, replacing the `.transcript table { display: block; overflow-x: auto }` rule; verify `just web-build` and `just web-lint` pass.
- [x] 2.2 Add a compact table to the conversation fixture in `web/scripts/web-shots.mjs`; run `just web-shots` and inspect the conversation images across blue, brown and sand palettes in both themes for readable borders, cell wrapping and no page-level horizontal scroll.
- [x] 2.3 Add a WebUI e2e layout case that mocks a wide assistant table: at 600px assert `.markdown-table` scrolls locally while the page does not overflow horizontally, and at 1280px assert the table uses the available content width; verify with `just web-e2e`.

## 3. Integration checks

- [x] 3.1 Run `just web-test`, `just web-lint`, `just web-build` and `just web-e2e` together and confirm they pass with the new dependency installed.
- [x] 3.2 Confirm the diff is limited to `web/` plus this change's artifacts (`git status`), so `api/`, `py/`, `rs/` and conformance stay untouched.

## Workflow follow-up

- Archive the change after review and implementation are complete.
