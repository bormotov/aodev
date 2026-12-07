# Tasks

## 1. Update the tool description

- [x] 1.1 Replace `ASK_USER_TOOL_SPEC.description` in `py/packages/core/src/aodev_core/user_input.py` with the policy text below, keeping the existing name and JSON parameter schema unchanged. Use adjacent string literals so the final text is one string: "Use this tool whenever you need a decision from the user or missing information to proceed. If uncertainty could materially affect scope, externally observable behavior, compatibility, or acceptance criteria, you must ask through this tool before continuing. Pausing execution and waiting for the user's response is a normal and expected part of the workflow, not an error. Do not make material decisions on the user's behalf and do not guess. For minor details you may make reasonable assumptions (record them); for anything material — ask. Each question is single- or multiple-choice with short option labels, and the user may also answer any question in free text." Verify the module imports and `ASK_USER_TOOL_SPEC.name` and `.parameters` are unchanged by running `uv run pytest py/packages/core/tests/test_user_input.py`.

- [x] 1.2 Extend `test_ask_user_tool_schema_advertises_structured_questions` in `py/packages/core/tests/test_user_input.py` to assert the description states that material uncertainty requires asking before continuing, that waiting is a normal workflow step, that material decisions and guesses are forbidden, that minor-detail assumptions must be recorded, and that the single/multiple-choice and free-text mechanics remain. Verify the new assertions fail against the previous description and pass after task 1.1.

## 2. Verification

- [x] 2.1 Run `uv run pytest py/packages/core/tests/test_user_input.py` and confirm every test passes.

- [x] 2.2 Run `uv run ruff check py/packages/core/src/aodev_core/user_input.py py/packages/core/tests/test_user_input.py` and `uv run ruff format --check py/packages/core/src/aodev_core/user_input.py py/packages/core/tests/test_user_input.py`; confirm both are clean.

- [x] 2.3 Run `just api-lint` and confirm it passes, showing that no OpenAPI or schema change is needed because the tool description is not part of the HTTP contract.

- [x] 2.4 Read `py/packages/server/src/aodev_server/built_in_skills/.agents/skills/asking-the-user/SKILL.md` and confirm the retained mechanics sentence keeps the `skills` spec statement "The tool description remains the source for call mechanics" true; record that no Skill change is required.

## Workflow follow-up

- Archive the change after review and merge.
