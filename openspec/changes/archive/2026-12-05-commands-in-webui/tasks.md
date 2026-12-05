# Tasks

## 1. Contract and template provenance

- [x] 1.1 Define optional template display metadata in `api/openapi.yaml` and the shared message schemas, including exact input, Unicode range semantics, marker offsets, and authorized message-read scope. Regenerate Python DTOs and WebUI types. Verify with `just api-lint` and `just web-gen-check`.
- [x] 1.2 Extend HTTP-only command conformance coverage for an admitted template through both submit routes, exercising exact slash text, structured formatting, unchanged expanded message text, and omission of display metadata from receipts and command events/history. Run against a disposable server using an externally configured template fixture.
- [x] 1.3 Capture shorthand input before parsing and generate annotations in the existing expansion pass. Verify identical prompt output, quoted and Unicode arguments, repeated substitutions, missing arguments, and append-mode defaults using the focused server command tests.
- [x] 1.4 Persist metadata atomically with template admission in the in-memory and SQLite stores. Project basic provenance and optional display metadata on authorized message history. Verify old rows, restart retention, session deletion, and no observable changes to other response projections. Document the additive migration and backup rollback in `AGENTS.md`.

## 2. Desktop command composer

- [x] 2.1 Add the capability-gated, paginated slash catalog and type filtering for the current session. Implement shared command icons, source and argument labels, active option feedback, and loading, empty, and error states. Verify focus, keyboard and pointer selection, Escape, multiline input, input-method composition, and session switching in WebUI tests.
- [x] 2.2 Connect the composer to the generated v2 submit route and handle ordinary turns plus both command receipt kinds. Verify exact input, literal escape and optimistic display, ordinary-only overrides, draft retention and problem display, model-stream attachment for templates, independent system admission, and v1 fallback in chat tests.

## 3. Command history and transcript

- [x] 3.1 Add paginated invocation history and command-aware session event handling independent of change-plan support. Verify receipt/SSE/history races, duplicate events, expired cursors, polling for running actions while disconnected, and session changes in chat tests.
- [x] 3.2 Insert system command rows into the existing transcript and render live statuses, compaction results, help, and search hits. Verify stable placement, command source labels and tooltips, literal text rendering, and distinct no-op, empty, unavailable, and failed outcomes.
- [x] 3.3 Render template commands in their linked user-message positions and add the accessible disclosure for the annotated expansion. Verify exact collapsed lines, argument highlighting, default markers, and fallback for older messages. Include a deterministic chat fixture for visual review of both command icon variants and the slash menu across the existing palettes.

## 4. Integrated verification

- [x] 4.1 Exercise keyboard discovery, template submission and reload, a system action and its outcome, and a literal slash in desktop browser coverage. Run the relevant WebUI tests and browser suite, check API conformance, and inspect the command screenshots from `just web-shots` in both themes.
