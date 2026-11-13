# Tasks

## 1. Baseline and inventory

- [x] 1.1 Confirm the working tree is clean apart from this change's planning files (`git status --short`), then record baseline gate results by running `just py-test`, `just py-lint`, `just api-lint` and `just conformance-py`; note any pre-existing failure so it is not attributed to the rename.
- [x] 1.2 Re-run the inventory and compare it with the table in `proposal.md`: `git grep -n -I -E 'aodev-tools|aodev_tools' -- . ':!openspec/changes/archive' ':!openspec/changes/rename-tools-to-devtools'` and `git grep -n -I -E '(^|[^A-Za-z0-9_./-])tools/' -- . ':!openspec/changes/archive' ':!openspec/changes/rename-tools-to-devtools'`; verify every hit is classified as dev tooling or agent tool and no new dev-tooling reference is unaccounted for.
- [x] 1.3 Check non-literal references with `git grep -n -E 'members|testpaths|extend-exclude|workspace' -- pyproject.toml justfile .gitignore` and `git ls-files | grep -E '\.github|\.vscode|\.idea|editorconfig|bootstrap'`; verify nothing beyond the manifest, `justfile` and `AGENTS.md` needs updating, and record that `scripts/bootstrap.sh` is not tracked.

## 2. Move the member and rename its identifiers

- [x] 2.1 Move the directory and import package with history: `git mv tools devtools` and `git mv devtools/src/aodev_tools devtools/src/aodev_devtools`; verify `git status --short` reports renames (`R`) rather than delete/add pairs.
- [x] 2.2 Update `devtools/pyproject.toml` to `name = "aodev-devtools"` and `aodev-devtools = "aodev_devtools:main"`, and update the module docstring, `prog=` string and stale-model hint in `devtools/src/aodev_devtools/__init__.py`; verify `git grep -n -E 'aodev-tools|aodev_tools' -- devtools` returns nothing.
- [x] 2.3 Update the root `pyproject.toml`: workspace `members`, root `dependencies`, `[tool.uv.sources]` and `[tool.pytest.ini_options].testpaths` to use `devtools` / `aodev-devtools`; verify `uv lock --check` no longer resolves the old member and `git grep -n -E 'aodev-tools|aodev_tools|"tools"' -- pyproject.toml` returns nothing.
- [x] 2.4 Update the remaining dev-tooling references: `justfile` (`api-lint` and any `gen-models` caller), `rs/xtask/src/main.rs` doc comment, and the `py/packages/server/src/aodev_server/api/models/__init__.py` docstring; verify `git grep -n -I -E 'aodev-tools|aodev_tools|(^|[^A-Za-z0-9_./-])tools/' -- . ':!openspec/changes/archive' ':!openspec/changes/rename-tools-to-devtools' ':!AGENTS.md'` returns no dev-tooling hits.
- [x] 2.5 Regenerate and sync the environment: `uv lock`, then `uv sync --frozen`; verify `uv run python -c "import aodev_devtools"` succeeds and `uv run python -c "import aodev_tools"` fails with `ModuleNotFoundError`.
- [x] 2.6 Verify the console script: `uv run aodev-devtools --help` exits 0 and lists the existing subcommands, and `uv run aodev --help` still lists only product commands; then commit the move and its direct reference updates as one rename-only commit and check `git show --stat` touches no unrelated path.

## 3. Documentation and terminology

- [x] 3.1 Update `AGENTS.md`: the layout tree (`devtools/`), the Python workspace-members sentence, the dependency-direction sentence, the "where tooling goes" table and sentence, and the commands list; verify `grep -n -E 'aodev-tools|aodev_tools|`tools/`' AGENTS.md` returns nothing and `grep -n 'devtools' AGENTS.md` shows each updated location.
- [x] 3.2 Add the Terminology rule to `AGENTS.md` ("tool" always means an agent tool; development tooling is "devtools"; Rust-specific tooling stays in `rs/xtask`); verify the rule is readable next to the layout or Python section and does not introduce the legacy names (which the guard would flag).
- [x] 3.3 Reconcile the bootstrap mention: if `scripts/bootstrap.sh` still does not exist, leave it absent and record the mismatch in the change summary instead of creating the script; only if it exists, update its `tools/`/`aodev-tools` output and template to `devtools/`/`aodev-devtools` and verify it writes the new names.

## 4. Guard test

- [x] 4.1 Add `devtools/tests/test_no_legacy_tooling_names.py` with a pure matcher and a tracked-file scan (`git ls-files -z`) over the allowlisted tree; allowlist only archived changes, this change's directory, `openspec/specs/repo-layout/` and the guard module, and anchor the directory pattern as `(^|[^A-Za-z0-9_./-])tools/`; verify `uv run pytest devtools/tests/test_no_legacy_tooling_names.py` passes.
- [x] 4.2 Add matcher unit cases that prove a synthetic `aodev_tools`/`aodev-tools`/root `tools/` reference fails while `aodev_core/tools.py`, `aodev_core/tools/`, `devtools/` and `rs/xtask` pass; verify the new test module passes and that `just py-test` now includes it through the updated `testpaths`.

## 5. Gates and clean-environment verification

- [x] 5.1 Run `just py-test` and `just py-lint`; verify both pass and that the guard test ran.
- [x] 5.2 Run `just api-lint`; verify it passes through `aodev-devtools` and that model staleness still fails when a generated model is temporarily edited (then restore it).
- [x] 5.3 Run `just conformance-py`; verify the suite passes against the locally started server.
- [x] 5.4 Run the Rust and web gates: `just rs-lint`, `just rs-test`, and after `just web-install`, `just web-gen-check`, `just web-lint`, `just web-test`; verify each passes unchanged.
- [x] 5.5 Verify from a clean checkout: create a temporary `git worktree` at the rename commit, run `uv lock --check` and `uv sync --frozen` there, then `uv run aodev-devtools --help`; verify the environment contains no `aodev-tools` distribution and the command works.
- [x] 5.6 Verify no legacy dev-tooling reference remains outside the allowlist by running the guard test in the clean worktree and by `git grep -n -I -E 'aodev-tools|aodev_tools|(^|[^A-Za-z0-9_./-])tools/' -- . ':!openspec/changes/archive' ':!openspec/changes/rename-tools-to-devtools' ':!openspec/specs/repo-layout' ':!devtools/tests/test_no_legacy_tooling_names.py'`; verify it returns no hits.

## 6. Integration and contributor handoff

- [x] 6.1 Walk the proposal's checklist against the finished tree: renames, references, guard, fresh environment, gates and commands; verify each item is either done or recorded as not applicable (bootstrap absent, no CI, no committed editor configuration).
- [x] 6.2 Verify the change summary tells contributors to run `uv sync` after pulling and lists the external items maintainers must update (shell aliases, IDE run configurations, CI configured outside the repository).

## Workflow follow-up

- Run `openspec validate rename-tools-to-devtools --strict` and fix any artifact warning before archiving.
- Archive the change once the rename commit and gates are accepted, then confirm the archived `repo-layout` spec carries the `## Purpose` section.
