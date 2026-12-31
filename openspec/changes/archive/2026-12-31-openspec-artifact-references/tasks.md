# Tasks

## 1. HTTP contract and conformance

- [x] 1.1 Define openspec-artifact-references, resolveProjectOpenSpecReference, selector rules, canonical targets, optional section descriptors and ambiguity problems in OpenAPI and shared schemas. Update API conventions and examples. Regenerate the installed system description and run `just api-lint`.
- [x] 1.2 Extend the OpenSpec conformance fixture with current and archived changes sharing a name, differing archive and creation dates, missing metadata, delta documents and distinct and duplicate section headings. Verify the existing fixture still exercises old reads.
- [x] 1.3 Add capability-gated HTTP-only tests for exact and former-name lookup, date narrowing, candidate diagnostics, invalid selectors, missing targets, disabled projects, compatibility checks, access isolation and section metadata. Confirm unsupported servers skip only the new cases.

## 2. Read-only resolution

- [x] 2.1 Implement canonical target validation over the existing bounded project reader. Test current and full archive names, missing documents, specific and skipped deltas, directory containment, symlinks and unchanged files.
- [x] 2.2 Implement explicit archive lookup separately from exact reads. Test ordinary and already-dated names, an active namesake, equal and unknown dates, conflicting date hints and deterministic ambiguous results before artifact selection.
- [x] 2.3 Share section extraction between Tasks reads and resolution. Test numbered and textual keys, Unicode, inserted lines, fenced examples, duplicates and missing keys against one-based source positions and unchanged checkbox counts.
- [x] 2.4 Regenerate server models and wire the authenticated resolver and capability. Exercise validation and problem payloads through the server tests. Confirm no database writes for reference storage, file mutations, turns or new OpenSpec events.

## 3. Addressable WebUI selection

- [x] 3.1 Run `just web-gen` and integrate generated types and capability gating. Verify older servers retain original browsing and receive no unsupported requests with client tests and `just web-gen-check`.
- [x] 3.2 Extend typed project and session routes and shared URL builders. Test round trips for all selectors in both namespaces, escaped names, malformed combinations and existing change, panel and Board routes.
- [x] 3.3 Drive both supported views from route selection. Test archive highlighting, explicit delta selection, stale responses, unavailable documents, manual refresh, session updates and no fallback to the first delta on a missing named target.
- [x] 3.4 Add keyboard-accessible section navigation and Copy link for current and archived selections. Test scroll after safe Markdown rendering, no jump on background refresh, missing and ambiguous headings, clipboard output and preservation of read-only checklists.

## 4. Browser and documentation coverage

- [x] 4.1 Add browser flows covering project and panel deep entry, reload, Back and Forward, switching archive entries, section focus and session dismissal. Run relevant `just web-e2e` tests and verify no chat actions fire during navigation.
- [x] 4.2 Update WebUI reference and visual fixtures. Explain literal URL semantics and explicit archive lookup in the relevant docs. Inspect `just web-shots` for both contexts at wide and narrow widths, including overflow and error states.

## 5. Integration verification

- [x] 5.1 Run `just api-lint`, `just py-lint`, `just py-test` and `just conformance-py`. Verify the enabled OpenSpec profile executes the new reference cases and existing OpenSpec behaviors still pass.
- [x] 5.2 Run `just web-lint`, `just web-test`, `just web-gen-check`, `just docs-memory` and `just docs-memory-check`. Review the diff and run `openspec validate openspec-artifact-references --strict`.
