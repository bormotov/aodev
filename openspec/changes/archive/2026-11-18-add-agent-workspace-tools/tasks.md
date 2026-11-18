# Tasks

## 1. Workspace settings and tool implementations

- [x] 1.1 Load and validate optional `[workspace].root` through the shared TOML config resolution. Test omitted, valid, relative, nonexistent and non-directory values. Document the key and its opt-in behavior in `docs/aodev.example.toml` and `AGENTS.md`.
- [x] 1.2 Implement `echo` with its advertised `text` argument and stub `raw` compatibility. Test verbatim output, empty text, call ID preservation and invalid argument objects.
- [x] 1.3 Implement workspace path resolution and turn-local `cd` in the Python server adapter. Test successful and unsuccessful navigation, independent state, rejected absolute paths, parent escapes, and symlink components including a symlink followed by `..`.
- [x] 1.4 Implement `ls` and `read` with strict arguments, bounded I/O and safe result presentation. Test sorted dotfiles, entry types, line ranges and endings, EOF, malformed UTF-8, special files, and truncation within the UTF-8 byte limit.
- [x] 1.5 Implement literal recursive `grep` with the shared workspace and limits. Test literal punctuation, stable path and line ordering, no matches, symlink and special-file skipping, non-UTF-8 inputs, and scan-limit errors.

## 2. CLI and HTTP turn wiring

- [x] 2.1 Use a shared registry factory keyed by declared tool mode. Build the CLI loop with a fresh registry for every input. Verify `run`/ `chat` configuration handling and `/tool echo`, fresh cwd between chat inputs, and empty advertisements for mode `none`.
- [x] 2.2 Use the same factory in the regular HTTP runner and preserve the conformance registry. With deterministic test backends, verify client and native workspace dispatch, turn isolation, cancellation, tool call and result events, persisted results, existing error handling, and successful HTTP turns on mode `none`.

## 3. Integration checks

- [x] 3.1 Run `just py-lint`, `just py-test` and `just api-lint`. Run `just conformance` against a temporary server in conformance mode and verify the existing profiles still pass over HTTP.
