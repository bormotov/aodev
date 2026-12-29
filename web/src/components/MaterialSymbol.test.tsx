// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import { MaterialSymbol } from "./MaterialSymbol";
import { IconButton } from "./ui";

afterEach(cleanup);

it("uses a bundled SVG and leaves the accessible name to the action", () => {
  render(
    <IconButton label="Edit setting">
      <MaterialSymbol name="edit" />
    </IconButton>,
  );
  const button = screen.getByRole("button", { name: "Edit setting" });
  expect(button).toHaveAttribute("title", "Edit setting");
  const icon = button.querySelector(".material-symbol");
  expect(icon).toHaveAttribute("aria-hidden", "true");
  expect(icon?.tagName).toBe("svg");
  expect(icon).toHaveAttribute("fill", "currentColor");
  expect(icon?.querySelector("path")?.getAttribute("d")).toMatch(/^M/);
});
it("rotates the left-pointing Take icon counterclockwise instead of mirroring it", () => {
  const { container } = render(
    <IconButton label="Take into chat">
      <MaterialSymbol name="pan_tool_alt_left" />
    </IconButton>,
  );
  expect(container.querySelector(".material-symbol path")).toHaveAttribute(
    "transform",
    "rotate(-90 480 -480)",
  );
});
