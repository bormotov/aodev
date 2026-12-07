// @vitest-environment jsdom
import { cleanup, render } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import { MarkdownText } from "./MarkdownText";

afterEach(cleanup);

it("renders a GFM table with header and body cells in authored order", () => {
  const { container } = render(
    <MarkdownText
      value={
        "| Artifact | Status |\n| --- | --- |\n| specs | done |\n| tasks | pending |"
      }
    />,
  );

  const wrapper = container.querySelector(".markdown-table");
  expect(wrapper).not.toBeNull();
  const table = wrapper?.querySelector("table");
  expect(table).not.toBeNull();

  const headers = Array.from(table?.querySelectorAll("thead th") ?? []).map(
    (cell) => cell.textContent,
  );
  expect(headers).toEqual(["Artifact", "Status"]);

  const rows = Array.from(table?.querySelectorAll("tbody tr") ?? []).map(
    (row) =>
      Array.from(row.querySelectorAll("td")).map((cell) => cell.textContent),
  );
  expect(rows).toEqual([
    ["specs", "done"],
    ["tasks", "pending"],
  ]);
  expect(container.textContent).not.toContain("|");
});

it("renders strikethrough and hardened autolinks", () => {
  const { container } = render(
    <MarkdownText value={"~~old~~ https://example.test/path"} />,
  );

  expect(container.querySelector("del")?.textContent).toBe("old");
  const link = container.querySelector("a");
  expect(link?.getAttribute("href")).toBe("https://example.test/path");
  expect(link?.getAttribute("target")).toBe("_blank");
  expect(link?.getAttribute("rel")).toBe("noopener noreferrer");
});

it("renders task list checkboxes as disabled state", () => {
  const { container } = render(
    <MarkdownText value={"- [x] done\n- [ ] pending"} />,
  );

  const boxes = Array.from(
    container.querySelectorAll<HTMLInputElement>("input[type='checkbox']"),
  );
  expect(boxes).toHaveLength(2);
  expect(boxes.every((box) => box.disabled)).toBe(true);
  expect(boxes.map((box) => box.checked)).toEqual([true, false]);
});

it("keeps unsafe content inert inside table cells", () => {
  const { container } = render(
    <MarkdownText
      value={
        "| Kind | Value |\n| --- | --- |\n| html | <script>alert(1)</script> |\n| image | ![x](https://example.test/a.png) |\n| link | [bad](javascript:alert(1)) |"
      }
    />,
  );

  expect(container.querySelector("script, img")).toBeNull();
  expect(container.querySelector('a[href^="javascript:"]')).toBeNull();
  expect(container.querySelectorAll("tbody tr")).toHaveLength(3);
});
