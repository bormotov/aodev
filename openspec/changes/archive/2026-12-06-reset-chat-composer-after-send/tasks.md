# Tasks

## 1. Restore compact composer after submission

- [x] 1.1 Update composer sizing so clearing accepted text restores the one-line height even while the textarea is disabled; verify the behavior with a regression test for accepted multi-line pasted input.
- [x] 1.2 Cover accepted chat-command submission and confirm rejected submissions keep the draft and its current editable height; verify with focused composer tests.

## 2. Verify WebUI behavior

- [x] 2.1 Run the relevant WebUI unit and browser tests and confirm the composer grows while composing, resets after acceptance, and remains usable after rejection.
