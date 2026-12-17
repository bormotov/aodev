# Built-in documentation memory

## Build and packaging

- Built-in documentation memory: `docs-memory.toml` at the repository root owns the curated
  Markdown sources, their file-default audiences and section overrides, and the build size
  limits. `just docs-memory` compiles the manifest into the git-ignored
  `py/packages/server/src/aodev_server/built_in_documentation/` package data
  (`manifest.json` plus `entries.jsonl`); `just docs-memory-check` fails when the artifact is
  stale. `just sync` regenerates it, and `just py-build` regenerates it before `uv build`, so a
  built wheel contains the artifact. Changes, archives, generated output, `workspace/`, hidden
  entries, non-Markdown files and empty documents are excluded. An unclassified chunk, invalid
  UTF-8, an oversized document or chunk, or a recognized secret fails the build without echoing
  the matched value. The artifact is deterministic for unchanged sources at one source revision;
  a package upgrade replaces it, and no user memory database migration runs. A package build
  without the artifact logs a warning at startup and omits the `built-in-documentation`
  capability; the runtime never scans the repository.

## Runtime indexing

- Built-in documentation runtime: the packaged artifact loads once at startup into an
  in-memory FTS5 source beside stored memory; it never writes to the user memory database.
  A missing, unreadable or invalid artifact logs one safe warning and leaves stored memory
  available while omitting `built-in-documentation`. Memory reads stay stored-only unless a
  client selects `origin=built-in` or an `audience`; a dual-audience chunk has one ID and text
  and matches each audience. Built-in records use system scope with every `source` field null and
  `doc_` IDs; `memory_read` and the HTTP detail read resolve them, while updates and deletes
  fail with `409 memory_read_only` (the tools report the read-only error). Memory statistics add
  a separate `documentation` object with availability and per-audience chunk counts; stored
  totals, scope counts, project counts and last write time are unchanged. The automatic digest
  reads stored memory only, and the trusted prompt appends a counts-only documentation catalog
  after Skill summaries and before the digest. A package upgrade replaces the artifact and needs
  no memory migration; an older package removes the capability and cannot resolve newer `doc_`
  IDs, while stored memory stays readable.

## HTTP filtering and statistics

The optional `built-in-documentation` capability advertises the packaged read-only
documentation source on the same Memory operations; it adds no route. List and search accept
optional `origin` (`stored`, `built-in`) and `audience` (`user`, `developer`, `all`); omitting
both reads stored memory, an audience implies `origin=built-in`, and `origin=stored` with an
audience or any unknown value returns `400 validation_error`. `MemoryEntry` additively carries
`origin`, `audiences`, and nullable `document` and `heading`. A built-in ID reads through
`getMemoryEntry`; PATCH and DELETE return `409 memory_read_only`, while an unknown ID stays
`404 memory_not_found`. `getMemoryStats` adds a separate `documentation` object with
availability and per-audience chunk counts; stored counts and the last write time exclude
documentation. Conformance gates these checks on the advertised capability.

## Moving indexed content

Keep the original audience when splitting a document. Register new Markdown sources
in `docs-memory.toml` and review any heading overrides. Hidden directories such as
`.agents/` are excluded. Keep essential reference material in the indexed documents.
Run `just docs-memory` and `just docs-memory-check`. Verify the affected paths,
headings and audiences in `entries.jsonl` because a current build alone cannot detect
a document missing from the manifest.
