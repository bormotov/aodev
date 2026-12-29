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
  expect(css).toContain(".shell.sidebar-collapsed .sidebar-resizer");
  expect(css).toContain(".sidebar-resizer");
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

it("keeps the catalog form fields stacked and actions spaced", () => {
  const css = readFileSync("src/style.css", "utf8");
  expect(css).toMatch(/\.catalog-form form\s*\{[^}]*display: grid/);
});

it("keeps switch state, focus, forced-colors and reduced-motion cues", () => {
  const css = readFileSync("src/style.css", "utf8");
  expect(css).toContain(".ui-switch input:checked + .ui-switch-track::after");
  expect(css).toContain("transform: translateX(1.35rem)");
  expect(css).toContain(".ui-switch input:focus-visible + .ui-switch-track");
  expect(css).toContain("@media (prefers-reduced-motion: reduce)");
  expect(css).toContain("@media (forced-colors: active)");
  expect(css).toContain(".layered-setting.is-overridden");
  expect(css).toContain("border-style: dashed");
  expect(css).toContain(".layered-setting.setting-cell");
  expect(css).toContain("grid-template-columns: minmax(0, 1fr) auto");
});

it("keeps primary project-board card actions filled", () => {
  const css = readFileSync("src/style.css", "utf8");
  expect(css).toContain(
    ".project-board-card-actions .icon-btn:not(.btn-primary, .btn-danger-fill)",
  );
});

it("keeps the product and conversation headers compact", () => {
  const css = readFileSync("src/style.css", "utf8");
  expect(css).toContain("--header-height: 2.5rem");
  expect(css).toContain(".page-actions .icon-btn");
  expect(css).toContain("width: 1.75rem;");
  expect(css).toContain(".chip");
  expect(css).toContain("padding: 0.05rem 0.375rem;");
});

it("shares one transcript surface with a distinct user band", () => {
  const css = readFileSync("src/style.css", "utf8");
  for (const token of [
    "--chat-surface",
    "--chat-user-bg",
    "--chat-ink",
    "--chat-muted",
    "--chat-link",
    "background: var(--chat-surface)",
    "background: var(--chat-user-bg)",
    "color: var(--chat-ink)",
    "color: var(--chat-muted)",
    "color: var(--chat-link)",
  ])
    expect(css).toContain(token);
  // Only the user message is a distinct band; agent prose and activity use the
  // shared document surface.
  for (const band of [
    "--chat-assistant-bg",
    "--chat-tool-bg",
    "--chat-auxiliary-bg",
  ])
    expect(css).not.toContain(band);
  // Auxiliary activity rows share the document background and indent one level.
  expect(css).toMatch(
    /\.transcript \.transcript-block-auxiliary \{[^}]*margin-inline-start/,
  );
});

it("uses the blue palette by default in light and dark system themes", () => {
  const css = readFileSync("src/style.css", "utf8");
  expect(css).toContain(":root:not([data-palette])");
  expect(css).toContain(':root[data-palette="blue"]');
  expect(css).toContain("--chat-surface: #fff");
  expect(css).toContain("--chat-surface: #1b2533");
  expect(css).toContain("--chat-user-bg: #e8efff");
  expect(css).toContain("--chat-user-bg: #23365b");
});

it("styles structured tool results with local overflow", () => {
  const css = readFileSync("src/style.css", "utf8");
  for (const selector of [
    ".tool-result-structured",
    ".tool-result-markdown",
    ".tool-result-text",
    ".structured-tree",
    ".tree-node > summary",
    ".tree-children",
    ".markdown-section",
    ".markdown-section-heading",
  ])
    expect(css).toContain(selector);
  expect(css).toMatch(/\.tool-result-structured,[\s\S]*?overflow-x: auto/);
});

it("defines brown and sand palettes through semantic theme variables", () => {
  const css = readFileSync("src/style.css", "utf8");
  for (const palette of ['[data-palette="brown"]', '[data-palette="sand"]'])
    expect(css).toContain(palette);
  expect(css).toContain("--chat-surface: #f2e7dc");
  expect(css).toContain("--chat-surface: #34271f");
  expect(css).toContain("--chat-surface: #f7efde");
  expect(css).toContain("--chat-user-bg: #e5d5c5");
  expect(css).toContain("--chat-user-bg: #493626");
  expect(css).toContain("--chat-user-bg: #eee2c7");
  expect(css).toContain("--chat-ink: #332b1d");
  expect(css).toContain("color: var(--chat-ink)");
  expect(css).toContain("color: var(--chat-link)");
});
