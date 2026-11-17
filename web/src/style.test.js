import { readFileSync } from "node:fs";
import { expect, it } from "vitest";

it("includes responsive and system color rules for the app", () => {
  const css = readFileSync("src/style.css", "utf8");
  expect(css).toContain("prefers-color-scheme: dark");
  expect(css).toContain("max-width: 700px");
});

it("defines design tokens with light and dark values", () => {
  const css = readFileSync("src/style.css", "utf8");
  for (const token of [
    "--bg: #f5f6f8",
    "--panel: #fff",
    "--ink: #1e2632",
    "--border: #d9dfe8",
    "--accent: #315bce",
    "--radius-md",
    "--space-3",
    "--text-secondary: 0.8125rem",
    "--text-ui: 0.875rem",
    "--text-prose: 0.9375rem",
    "--text-title: 1rem",
    "--measure: 120ch",
    "--shadow-1",
  ])
    expect(css).toContain(token);
  expect(css).toContain("--bg: #111722");
  expect(css).toContain("--panel: #1b2533");
  expect(css).toContain("--ink: #e7edf5");
  expect(css).toContain("--border: #39495b");
  expect(css).toContain("--accent: #8caaff");
  expect(css).toContain("color-scheme: light dark");
});

it("defines responsive shell navigation rules", () => {
  const css = readFileSync("src/style.css", "utf8");
  expect(css).toContain(".shell.sidebar-collapsed .sidebar");
  expect(css).toContain(".sidebar.open");
  expect(css).toContain(".drawer-overlay");
  expect(css).toContain(".collapse");
  expect(css).toContain(".skip-link:focus");
});

it("styles the shared primitives", () => {
  const css = readFileSync("src/style.css", "utf8");
  for (const selector of [
    ".btn-primary",
    ".icon-btn",
    ".card",
    ".status-dot-ok",
    ".status-dot-error",
    ".badge",
    ".kv-row",
    ".empty-state",
    ".ui-menu",
    ".ui-popover",
    ".ui-tooltip",
    ".ui-dialog",
  ])
    expect(css).toContain(selector);
});
