import { readFileSync } from "node:fs";
import { expect, it } from "vitest";

it("includes responsive and system color rules for the app", () => {
  const css = readFileSync("src/style.css", "utf8");
  expect(css).toContain("prefers-color-scheme: dark");
  expect(css).toContain("max-width: 700px");
});
