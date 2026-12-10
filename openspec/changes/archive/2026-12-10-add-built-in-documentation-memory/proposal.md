# Proposal

## Why

An installed AoDev server ships without the documentation that lives in its source repository. An agent running on that installation cannot recall how AoDev works or how to use it, even though Memory already gives agents persistent, searchable knowledge. The application's own documentation should be available through that same memory surface and stay versioned with the package.

## What Changes

- Compile curated repository documentation at package build time into a read-only JSONL memory artifact (`manifest.json` plus `entries.jsonl`) shipped inside `aodev-server`.
- Chunk Markdown by heading, classify every chunk into at least the `user` and `developer` audiences, allow one chunk to carry both audiences, and fail the build when a source chunk is unclassified.
- Load the artifact at server startup as a read-only source behind the existing Memory interface. No separate API, agent tool, or UI subsystem is introduced.
- Keep default memory behavior unchanged: search and list return stored user memory unless the client explicitly selects documentation through `audience` or `origin`.
- Expose documentation through the existing memory read paths, with a stable `built-in` origin, audience labels, and a dedicated read-only mutation error.
- Add a short documentation catalog to the turn prompt and keep full documentation chunks out of the automatic digest.
- Add a System -> Memory source/audience filter and read-only documentation presentation. A separate documentation digest quota is deferred.
- Extend conformance coverage and update the built-in `using-memory` guidance.

## Capabilities

### New Capabilities

- `built-in-documentation`: build-time documentation compilation, source classification, chunk and artifact shape, package distribution, and read-only source loading.

### Modified Capabilities

- `memory`: documentation participation in memory reads, `origin` and `audiences` on records, audience and origin filters, default read behavior, read-only mutation errors, memory tool arguments, and guide text.
- `agent-loop`: documentation catalog in the prompt and exclusion of documentation chunks from the automatic digest.
- `http-api-contract`: `built-in-documentation` capability advertisement, Memory entry fields, query parameters, and the read-only problem code.
- `webui`: System Memory source and audience filtering with read-only documentation entries.
- `api-conformance`: capability-gated coverage for documentation search and read, filters, and read-only mutations.

## Impact

- New devtools documentation compiler, a `just` generation target, and generated package data in `aodev-server`; the artifact is git-ignored and rebuilt for packaging and CI checks.
- Core domain records, memory protocols and service composition, prompt assembly, and memory tools.
- OpenAPI components and parameters, generated Web UI types, conformance tests, and the System Memory panel.
- No user memory database migration. Existing memory, sessions, and stored data are unchanged; a package upgrade replaces the documentation artifact.
- No new runtime dependency. The runtime reuses SQLite FTS5 already used by the Python memory store.
