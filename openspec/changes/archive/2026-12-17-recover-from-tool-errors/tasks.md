# Tasks

## 1. Loop behavior

- [x] 1.1 Change the client-mode dispatch in `aodev_core/loop.py` so a lookup or invocation failure persists the diagnostic result and continues; verify with a core test where the first call fails, a sibling call still runs, and the model is called again
- [x] 1.2 Keep assignment disposition termination and its skipped sibling replies; verify the existing disposition tests still pass
- [x] 1.3 Update the core tests that assert a terminal tool error (`test_loop.py::test_tool_error_ends_the_turn`, the malformed `ask_user` case in `test_user_input.py`); verify the turn finishes and every stored call has a linked reply
- [x] 1.4 Update server and CLI tests that assert `tool_error` (`test_api.py`, `test_cli.py`, `test_edit_integration.py`) and verify the new finished-turn outcome

## 2. Contract and conformance

- [x] 2.1 Update `api/CONVENTIONS.md` and the turn failure descriptions or examples that present `tool_error` as current behavior, keeping it documented for historical turns; verify `just api-lint`
- [x] 2.2 Rewrite the `/tool fail example` conformance case in `api/conformance/tests/test_authors.py` to assert `tool.returned` plus a finished turn and no `turn.failed`, keeping the `/fail` source case; verify `just conformance-py`
- [x] 2.3 Check the remaining conformance tests for assumptions that a tool failure ends the turn and update them; verify the full conformance suite

## 3. Documentation

- [x] 3.1 Update the developer docs and built-in guides that describe tool failure handling (`docs/server-resources.md`, `docs/sessions.md`, `docs/workspace-tools.md` if affected); verify no indexed document still says a tool error fails the turn
- [x] 3.2 Rebuild the documentation artifact with `just docs-memory` and verify `just docs-memory-check`

## 4. Integration verification

- [x] 4.1 Run `just py-lint` and `just py-test` from the repository root and fix every failure
- [x] 4.2 Run `just api-lint` and `just conformance-py` and fix every failure
- [x] 4.3 Run `just web-test` if any displayed state or label changes
