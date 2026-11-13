# Design

## Context

See `proposal.md` - Why. The current tree has one Python workspace member for development tooling
at `tools/` with distribution `aodev-tools`, import package `aodev_tools`, console script
`aodev-tools`. Its pyproject declares a `uv_build` backend, so the import package name must match
the distribution's module name after the rename. `uv.lock` pins the member as an editable package at
`tools`, and `py/packages/server/.../api/models/__init__.py` documents the command in a hand-written
docstring (only the per-schema modules are generated).

The repository has no CI configuration and no `scripts/bootstrap.sh` despite the AGENTS.md mention,
so the rename touches fewer integration points than the proposal originally assumed. A
case-insensitive search is not needed: the legacy identifiers are lowercase.

## Goals / Non-Goals

**Goals:**

- One unambiguous vocabulary: agent tools versus devtools.
- A mechanical, history-preserving rename that keeps the tree buildable in a single commit.
- A permanent, low-maintenance guard that makes the old names hard to reintroduce.

**Non-Goals:**

- Renaming or reshaping agent-tool code, `rs/xtask`, `scripts/`, or `api/conformance`.
- Changing command behaviour, options, output or the contents of the dev tooling package.
- Rewriting archived OpenSpec changes.

## Decisions

### `aodev-devtools`, not `aodev-dev`

Use `aodev-devtools` for the distribution and console script, and `aodev_devtools` for the import
package. `aodev-dev` reads like a development build of the product, and `dev` is a common environment
name; `devtools` states the purpose and matches `rs/xtask`'s "tooling that is not the product" role.
Alternatives considered: `aodev-dev` (ambiguous), keeping `aodev-tools` with only the directory
renamed (leaves the import-package collision).

### One commit for the move and its direct references

Use `git mv` for both the directory and `src/aodev_tools` → `src/aodev_devtools`, then update the
workspace manifest in the same commit. The proposal's "nothing else" is interpreted as "nothing
unrelated": a move-only commit would leave `pyproject.toml` pointing at a missing member and the
repository unbuildable at that revision. Git still detects the renames because file contents are
unchanged except for the package and command names. Unrelated cleanups are forbidden in that commit.

### Guard test in `devtools/tests`

Add `devtools/tests/test_no_legacy_tooling_names.py`, a pytest test that:

- obtains the tracked file list with `git ls-files -z` (so build output, `.venv`, `.git` and
  untracked local files are ignored);
- skips an explicit allowlist: `openspec/changes/archive/`, this change's own directory
  (`openspec/changes/rename-tools-to-devtools/`), `openspec/specs/repo-layout/` (the capability that
  must name the forbidden tokens to define them) and the guard module itself;
- fails when any remaining file contains `aodev-tools`, `aodev_tools`, or a root `tools/` path
  reference;
- anchors the directory pattern as `(^|[^A-Za-z0-9_./-])tools/` so `aodev_core/tools.py`,
  `aodev_core/tools/` and `devtools/` never match;
- exposes the matcher as a pure function so unit cases can prove both the failure and the
  agent-tool false-positive cases without touching the worktree.

The test lives in `devtools/` because it is development tooling; `pytest` picks it up once
`testpaths` adds `devtools`. Keeping the allowlist inside the test (not a data file) means the
guard is reviewed whenever it is widened. It stays permanently: it costs milliseconds and prevents
exactly the drift this change exists to stop.

Alternatives considered: a pre-commit hook (not everyone uses hooks, and none is configured today),
a ruff rule (cannot express path-shaped literals), and a one-off script in `scripts/` (not a gate).

### Regenerate, do not hand-edit, the lock file

`uv.lock` is generated: run `uv lock` after the manifest edits and verify with `uv sync --frozen`.
The lock entries for `aodev-tools` and `editable = "tools"` must disappear rather than be renamed by
hand. `pyproject.toml` changes: workspace `members`, root `dependencies`, `[tool.uv.sources]` and
`testpaths`; `[tool.ruff].extend-exclude` only lists `rs` and `web`, so it needs no change.

### Documentation edits are part of the rename

`AGENTS.md` gets the new layout entry, the updated "where tooling goes" table and sentence, the
dependency-direction sentence, the commands list, and a short Terminology rule. `rs/xtask/src/main.rs`
and the DTO module docstring get the new path/command. No new dependency is introduced.

## Risks / Trade-offs

- **A missed reference outside the tracked tree** (IDE run configurations, shell aliases, CI configured
  outside the repo) → inventory covers tracked files only; the proposal lists the external items for
  maintainers, and the guard catches anything that later enters the repository.
- **The allowlist hides drift** → it is limited to historical archives, this change, the defining
  capability spec and the guard itself; any broader entry needs review.
- **`uv lock` needs registry access** → dependencies are unchanged, and `uv sync --frozen` verifies
  the regenerated lock in a clean checkout.
- **Open branches touching `tools/` conflict** → land the rename before new work starts in the
  member; Git rename detection usually carries the changes over.
- **Stale `.venv` keeps `aodev_tools`** → verify in a clean checkout and tell contributors to run
  `uv sync` after pulling.
- **The guard flags generated or vendored text** → it scans tracked text only and ignores binary
  content by decoding with replacement; if a legitimate new exception appears, it is added to the
  allowlist in the same change that introduces it.

## Migration Plan

1. Baseline on a clean worktree: run the existing gates so failures are attributable.
2. `git mv` the directory and the import package, then update the workspace manifest, `justfile`,
   DTO docstring, `rs/xtask` comment and `AGENTS.md` in one commit.
3. `uv lock` and `uv sync --frozen`; confirm `aodev_devtools` imports and `aodev_tools` is gone.
4. Add the guard test and run `py-test`, `py-lint`, `api-lint`, `conformance-py`, `web-*` and `rs-*`.
5. If `scripts/bootstrap.sh` exists by then, update and smoke-test it; otherwise record that the
   AGENTS.md reference has no tracked script and leave the bootstrap step as a follow-up for the
   maintainer who owns that script.

Rollback: revert the single commit and run `uv sync`; there is no data migration and no persisted
state to restore.

## Open Questions

None blocking. The guard stays permanently with the allowlist above. If `aodev-devtools` proves too
long in daily use, the rename can be revisited as its own change; the capability spec only fixes the
"devtools" vocabulary rule, not the exact length of the distribution name.
