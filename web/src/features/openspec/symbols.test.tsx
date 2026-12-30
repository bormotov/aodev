// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";
import { cleanup, render } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import { MaterialSymbol } from "../../components/MaterialSymbol";
import { OPENSPEC_SYMBOLS, openspecActionSymbol } from "./symbols";

afterEach(cleanup);

it("maps OpenSpec commands and controls to central Material Symbols", () => {
  expect(OPENSPEC_SYMBOLS.back).toBe("arrow_back");
  expect(OPENSPEC_SYMBOLS.refresh).toBe("refresh");
  expect(OPENSPEC_SYMBOLS.copyLink).toBe("content_copy");
  expect(openspecActionSymbol("propose")).toBe("add");
  expect(openspecActionSymbol("explore")).toBe("explore");
  expect(openspecActionSymbol("continue")).toBe("arrow_forward");
  expect(openspecActionSymbol("apply")).toBe("play_arrow");
  expect(openspecActionSymbol("archive")).toBe("archive");
  expect(openspecActionSymbol("custom")).toBe("play_arrow");
});

it("registers every mapped Material Symbol with a bundled path", () => {
  const names = [
    OPENSPEC_SYMBOLS.back,
    OPENSPEC_SYMBOLS.refresh,
    OPENSPEC_SYMBOLS.copyLink,
    ...Object.values(OPENSPEC_SYMBOLS.actions),
  ] as const;
  const { container } = render(
    names.map((name) => <MaterialSymbol key={name} name={name} />),
  );
  const icons = Array.from(container.querySelectorAll("svg.material-symbol"));
  expect(icons).toHaveLength(names.length);
  for (const icon of icons) {
    expect(icon.getAttribute("aria-hidden")).toBe("true");
    expect(icon.querySelector("path")?.getAttribute("d")).toMatch(/^[mM]/);
  }
});
