# Tasks

## 1. Bounded file reading

- [x] 1.1 Add `CatTool` in `workspace.py` with a strict `path` schema and reuse the existing workspace open, read and output limits. In `test_workspace.py`, verify full text beyond 200 lines, preserved line endings, empty files, relative resolution after `cd`, call ID, argument and filesystem errors, invalid UTF-8, and both byte limits. Run these alongside the existing `read` tests.

## 2. Tool registration

- [x] 2.1 Register `cat` in `build_tools` with the shared turn-local workspace. Update `test_composition.py` to verify client and native tool modes, absence without a workspace or with tool mode `none`, and regular server inventory registration. Check that the conformance profile continues to use its existing registry.
- [x] 2.2 Update the workspace tool lists in `AGENTS.md` and `docs/aodev.example.toml`. Verify the documented availability and the distinction between `cat` and `read` match the schemas and registry.

## 3. Entry-point verification

- [x] 3.1 Exercise a deterministic `cat` call through a Python CLI turn and a regular HTTP turn with a configured workspace. Verify the model sees `cat`, the returned content belongs to the original call ID, and the HTTP tool event and inventory carry the `cat` name. Run the affected server tests and `just py-lint`.
