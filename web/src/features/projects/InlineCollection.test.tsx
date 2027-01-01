// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";
import { cleanup, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import {
  type InlineCollectionGroup,
  InlineCollectionRow,
} from "./InlineCollection";

afterEach(cleanup);

function group(
  patch: Partial<InlineCollectionGroup> = {},
): InlineCollectionGroup {
  return {
    key: "results",
    name: "result texts",
    items: [],
    total: 0,
    expanded: false,
    controls: "results-list",
    toggle: () => {},
    ...patch,
  };
}

const icon = (key: string) => ({ key, node: <span>{key}</span> });

describe("inline collection row", () => {
  it.each([0, 3])("shows no overflow control for %s entries", (count) => {
    render(
      <InlineCollectionRow
        label="Results"
        onLabelToggle={() => {}}
        groups={[
          group({
            items: Array.from({ length: Math.min(count, 3) }, (_, index) =>
              icon(`item-${index}`),
            ),
            total: count,
          }),
        ]}
      />,
    );
    expect(screen.getByRole("button", { name: "Results" })).toBeVisible();
    expect(screen.queryByRole("button", { name: /^Show / })).toBeNull();
  });

  it("keeps one + after each group and toggles only its own collection", async () => {
    const user = userEvent.setup();
    const texts = vi.fn();
    const outputs = vi.fn();
    render(
      <InlineCollectionRow
        label="Results"
        onLabelToggle={() => {}}
        groups={[
          group({
            key: "texts",
            name: "result texts",
            items: [icon("a"), icon("b"), icon("c")],
            total: 5,
            toggle: texts,
          }),
          group({
            key: "outputs",
            name: "output artifacts",
            items: [icon("d"), icon("e"), icon("f")],
            total: 4,
            toggle: outputs,
          }),
        ]}
      />,
    );
    const textOverflow = screen.getByRole("button", {
      name: "Show result texts (+2)",
    });
    const outputOverflow = screen.getByRole("button", {
      name: "Show output artifacts (+1)",
    });
    expect(textOverflow).toHaveAttribute("title", "Show result texts (+2)");
    expect(outputOverflow).toHaveAttribute(
      "title",
      "Show output artifacts (+1)",
    );
    await user.click(textOverflow);
    expect(texts).toHaveBeenCalledTimes(1);
    expect(outputs).not.toHaveBeenCalled();
    await user.click(outputOverflow);
    expect(outputs).toHaveBeenCalledTimes(1);
  });

  it("renders only the + when a collection has no previews", () => {
    render(
      <InlineCollectionRow
        label="Results"
        onLabelToggle={() => {}}
        groups={[group({ total: 5 })]}
      />,
    );
    expect(
      screen.getByRole("button", { name: "Show result texts (+5)" }),
    ).toBeVisible();
  });

  it("caps a group at three icons and counts the rest as hidden", () => {
    render(
      <InlineCollectionRow
        label="Results"
        onLabelToggle={() => {}}
        groups={[
          group({
            items: [icon("a"), icon("b"), icon("c"), icon("d"), icon("e")],
            total: 5,
          }),
        ]}
      />,
    );
    expect(screen.getAllByText(/^[a-e]$/)).toHaveLength(3);
    expect(
      screen.getByRole("button", { name: "Show result texts (+2)" }),
    ).toBeVisible();
  });

  it("toggles the label view and announces group expansion", async () => {
    const user = userEvent.setup();
    const label = vi.fn();
    render(
      <InlineCollectionRow
        label="Results"
        labelExpanded={false}
        labelControls="history"
        onLabelToggle={label}
        groups={[
          group({
            items: [icon("a")],
            total: 2,
            expanded: true,
            controls: "texts",
          }),
        ]}
      />,
    );
    await user.click(screen.getByRole("button", { name: "Results" }));
    expect(label).toHaveBeenCalledTimes(1);
    const overflow = screen.getByRole("button", {
      name: "Show result texts (+1)",
    });
    expect(overflow).toHaveAttribute("aria-expanded", "true");
    expect(overflow).toHaveAttribute("aria-controls", "texts");
  });
});
