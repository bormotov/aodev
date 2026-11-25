# Tasks

## 1. Exa Skill prompt assertion

- [x] 1.1 Replace the obsolete literal sentence assertion in `test_exa_end_to_end_search_skill_and_detach` with an assertion that the current `sample_skill` body appears in the final model request after `load_skill`; retain the existing tool-result, Skill edit, and detach checks. Verify with `./.venv/bin/pytest -q py/packages/server/tests/test_api.py::test_exa_end_to_end_search_skill_and_detach`.

## 2. Python regression suite

- [x] 2.1 Run `just py-test` and confirm the full Python suite passes, including the Exa/Skill integration test.
