// @vitest-environment jsdom
import { cleanup, render } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import {
  detectToolResultContent,
  ToolResultContent,
} from "./ToolResultContent";

afterEach(cleanup);

it("detects a JSON object and its value", () => {
  const detected = detectToolResultContent('{"ok": true, "count": 2}');
  expect(detected.format).toBe("json");
  if (detected.format === "json") {
    expect(detected.value).toEqual({ ok: true, count: 2 });
  }
});

it("detects a YAML mapping and its value", () => {
  const detected = detectToolResultContent("name: release\nitems:\n  - one\n");
  expect(detected.format).toBe("yaml");
  if (detected.format === "yaml") {
    expect(detected.value).toEqual({ name: "release", items: ["one"] });
  }
});

it("detects Markdown headings before YAML-like lists", () => {
  const detected = detectToolResultContent(
    "# Release notes\n\n- Added trees\n",
  );
  expect(detected.format).toBe("markdown");
});

it("keeps malformed JSON as literal text", () => {
  expect(detectToolResultContent('{"ok": ').format).toBe("text");
});

it("keeps malformed YAML as literal text", () => {
  expect(detectToolResultContent("key: [unclosed").format).toBe("text");
});

it("keeps ordinary text literal", () => {
  expect(
    detectToolResultContent("Archive succeeded.\nsecond line").format,
  ).toBe("text");
});

it("renders a JSON result as a structured tree", () => {
  const { container } = render(<ToolResultContent text={'{"ok": true}'} />);
  expect(container.querySelector('[data-format="json"]')).not.toBeNull();
  expect(container.querySelector(".structured-tree")).not.toBeNull();
});

it("renders a YAML result as a structured tree", () => {
  const { container } = render(<ToolResultContent text={"name: release"} />);
  expect(container.querySelector('[data-format="yaml"]')).not.toBeNull();
  expect(container.querySelector(".structured-tree")).not.toBeNull();
});

it("renders detected Markdown through the safe renderer", () => {
  const { container } = render(
    <ToolResultContent text={"# Notes\n\n**done**"} />,
  );
  expect(container.querySelector('[data-format="markdown"]')).not.toBeNull();
  expect(container.querySelector('[role="heading"]')?.textContent).toBe(
    "Notes",
  );
  expect(container.querySelector("strong")?.textContent).toBe("done");
});

it("keeps plain text line breaks and whitespace", () => {
  const { container } = render(
    <ToolResultContent text={"Archive succeeded.\n  second line"} />,
  );
  const pre = container.querySelector("pre.tool-result-text");
  expect(pre?.textContent).toBe("Archive succeeded.\n  second line");
});
