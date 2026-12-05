# Tasks

## 1. Exec launch diagnostics

- [x] 1.1 Classify file-not-found errors at the existing directory validation and launch boundaries. In `py/packages/server/tests/test_exec.py`, verify distinct replies for `for`, an arbitrary missing executable using the same template, a missing startup directory, and a script with a missing interpreter. Cover ambiguous launch metadata and verify that an available executable still runs.
- [x] 1.2 Format the executable display name and verify that the existing tool reply omits unsafe names, secrets, full paths, and other arguments. Run `uv run pytest py/packages/server/tests/test_exec.py` and the existing tool failure reply tests.
