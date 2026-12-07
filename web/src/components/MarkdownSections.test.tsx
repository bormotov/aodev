// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import { MarkdownSections } from "./MarkdownSections";

afterEach(cleanup);

const document = [
  "# Parent",
  "",
  "Parent body",
  "",
  "## Child",
  "",
  "Child body",
  "",
  "### Grandchild",
  "",
  "Grand body",
  "",
  "## Sibling",
  "",
  "Sibling body",
].join("\n");

it("nests heading sections by level", () => {
  const { container } = render(<MarkdownSections value={document} />);
  const sections = Array.from(
    container.querySelectorAll<HTMLDetailsElement>("details.markdown-section"),
  );
  expect(sections).toHaveLength(4);
  expect(sections.map((section) => section.open)).toEqual([
    true,
    true,
    true,
    true,
  ]);
  expect(
    Array.from(container.querySelectorAll('[role="heading"]')).map(
      (heading) => heading.textContent,
    ),
  ).toEqual(["Parent", "Child", "Grandchild", "Sibling"]);
});

it("collapses only the selected heading and its subtree", () => {
  const { container } = render(<MarkdownSections value={document} />);
  const [parent, child, , sibling] = Array.from(
    container.querySelectorAll<HTMLDetailsElement>("details.markdown-section"),
  );

  fireEvent.click(child.querySelector("summary") as HTMLElement);

  expect(child.open).toBe(false);
  expect(parent.open).toBe(true);
  expect(sibling.open).toBe(true);
  expect(child.textContent).toContain("Child body");
  expect(child.textContent).toContain("Grand body");
});

it("does not treat headings inside fenced code as sections", () => {
  const { container } = render(
    <MarkdownSections
      value={"# Top\n\n```md\n# not a heading\n```\n\nAfter"}
    />,
  );
  const sections = container.querySelectorAll("details.markdown-section");
  expect(sections).toHaveLength(1);
  expect(
    Array.from(container.querySelectorAll('[role="heading"]')).map(
      (heading) => heading.textContent,
    ),
  ).toEqual(["Top"]);
  expect(container.querySelector("pre")?.textContent).toBe("# not a heading\n");
});

it("renders content before the first heading as a preamble", () => {
  render(<MarkdownSections value={"Intro text\n\n# Title\n\nBody"} />);
  expect(screen.getByText("Intro text")).toBeTruthy();
  expect(screen.getByText("Body")).toBeTruthy();
});

it("keeps inline heading formatting and closing hashes", () => {
  const { container } = render(
    <MarkdownSections value={"## **Bold** heading ##\n\n## C#\n"} />,
  );
  const headings = Array.from(container.querySelectorAll('[role="heading"]'));
  expect(headings[0].querySelector("strong")?.textContent).toBe("Bold");
  expect(headings[1].textContent).toBe("C#");
});

it("keeps unsafe Markdown inert", () => {
  const { container } = render(
    <MarkdownSections
      value={
        "# Safe\n\n<script>alert(1)</script>\n\n![x](https://example.test/a.png)\n\n[bad](javascript:alert(1))"
      }
    />,
  );
  expect(container.querySelector("script, img")).toBeNull();
  expect(container.querySelector('a[href^="javascript:"]')).toBeNull();
});
