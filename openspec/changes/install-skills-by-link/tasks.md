# Tasks

## 1. HTTP contract

- [x] 1.1 Add the four installation operations, `skill-installation` capability, target and action unions, strict request schemas, provenance, and problem examples in `api/`. Verify with `just api-lint` and regenerate the Python API models.
- [x] 1.2 Add capability-gated HTTP conformance cases for route discovery, auth, target scope, invalid payloads, and preview ownership where multiple viewers are available. Keep the suite HTTP-only and independent of GitHub availability, and verify with `just conformance-py`.

## 2. GitHub source and review

- [x] 2.1 Implement the bounded GitHub resolver and commit-pinned tree and blob fetches. Use transport fixtures to cover repository, folder, and Markdown file links, slash-containing refs, ambiguity, unsupported origins, redirects, truncated trees, rate limits, and timeouts.
- [x] 2.2 Implement entry parsing, reference traversal, text eligibility and manifest generation. Verify path containment, cyclic references, text layout, script and binary exclusion, invalid UTF-8, aliases, budget exhaustion, and skip reasons with fixture-based tests.
- [x] 2.3 Implement the viewer-bound preview registry and explicit decision handling. Verify expiry, cancellation, conflicting actions, concurrent requests, replay after a lost response, and confirmation using reviewed bytes after a source branch moves.

## 3. Installation destinations

- [x] 3.1 Extend the Skill store protocol and both store implementations for imported bundle data and provenance. Add an ordered SQLite migration and verify backup, reopening, the previous schema's Skill IDs and attachments, ordinary editing, and deletion cleanup.
- [x] 3.2 Implement managed create and compare-and-replace inside the existing write transaction. Test preserved IDs and project labels, attached records, historical duplicates, stale previews after ordinary edits, concurrent name collisions, and failed writes.
- [x] 3.3 Implement workspace eligibility, safe manifest paths, conflict inventory, and recoverable publication for new packages, existing packages, and flat Skills. Test cross-source namesakes, symlink and alias rejection, stale inventories, failure rollback, restart recovery, and preservation of unrelated files.
- [x] 3.4 Add workspace provenance and publish confirmed changes to the disk catalog and qualified reference lookup. Test attachment and turn resolution immediately after install, after replacement, and after restart. Verify unrelated external edits retain the startup snapshot behavior.

## 4. Composition and user interface

- [x] 4.1 Wire the installer into regular Python server composition, register the authenticated operations, and return the committed result and provenance through existing mappers. Verify with server HTTP tests using injected GitHub fixtures for success, cancellation, stale conflict, and unsupported deployments. Update affected repository guidance with target selection, import limits, and migration rollback.
- [x] 4.2 Regenerate web API types and add the capability-gated Skills screen flow. Verify with component tests for target selection, safe preview, skip warnings, replacement details, keyboard cancellation, retriable errors, provenance, and invalidation of Skill lists and agent picker queries.

## 5. Integrated verification

- [x] 5.1 Run `just api-lint`, `just conformance-py`, `just py-test`, `just web-gen-check`, and `just web-test`. Verify the flow against a regular server with deterministic source fixtures for both destinations, including replacing and attaching a workspace Skill without a restart.
