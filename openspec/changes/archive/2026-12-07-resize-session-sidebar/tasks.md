# Tasks

## 1. Sidebar width interaction

- [x] 1.1 Add persisted width state, clamping, and a vertical separator with pointer dragging, arrow-key steps, Home/double-click reset, and separator ARIA values to `Shell`; verify Shell tests cover keyboard adjustment, reset, bound clamping and remembered width.
- [x] 1.2 Apply the width through `--sidebar-width`, style the separator, hide it in collapsed and narrow states, and add the resize label; verify the Shell tests, style assertions and `web-lint` pass.

## 2. Guidance and visual review

- [x] 2.1 Update `AGENTS.md` and `docs/ui-guidelines.md` to describe the resizable desktop sidebar and its persisted preference; verify neither still describes the width as fixed.
- [x] 2.2 Refresh deterministic screenshots and verify the separator renders between the sidebar and conversation at the default width.

## 3. Integration verification

- [x] 3.1 Run `just web-test`, `just web-lint` and `just web-build`; verify all pass.
- [x] 3.2 Run relevant Playwright layout coverage and verify the default sidebar layout, collapsed state and narrow drawer still pass.
