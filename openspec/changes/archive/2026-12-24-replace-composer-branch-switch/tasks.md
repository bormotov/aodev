# Tasks

## 1. Composer actions

- [x] 1.1 Replace the composer switch in web/src/features/chat/Chat.tsx with a capability-gated direct branch action using submitBranch. Add component tests for ordinary Send and Enter, literal branch input, absent capability, blank drafts, pending requests, Stop, failure with preserved draft and retry without duplicate submission.
- [x] 1.2 Update web/src/strings.ts, composer icons and web/src/style.css. Remove obsolete composer switch styling. Verify accessible names, hover and focus hints, primary styling and keyboard activation in WebUI tests.
- [x] 1.3 Replace the composer switch geometry and toggle steps in web/e2e/user-input.spec.ts with checks for adjacent ordered buttons, ordinary Enter staying in the source and direct branching opening the child. Verify the separate ask_user switch and subtree deletion flows still pass.
- [x] 1.4 Update docs/ui-guidelines.md and web/AGENTS.md to distinguish direct text branching from the structured answer switch. Document literal text handling and run `just docs-memory` followed by `just docs-memory-check`.

## 2. Integration checks

- [x] 2.1 Run `just web-lint`, `just web-test`, `just web-gen-check` and `just web-e2e`. Confirm command selection, Shift+Enter and focus restoration still work.
- [x] 2.2 Use `just web-shots` and inspect narrow and wide layouts in light and dark themes. Confirm distinguishable arrows, visible focus, equal targets, no overflow and bottom alignment with multiline drafts.
