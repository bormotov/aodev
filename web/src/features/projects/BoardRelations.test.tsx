// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";
import { cleanup, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it } from "vitest";
import { text as ui } from "../../strings";
import {
  BoardBlockerStrip,
  BoardLinksSection,
  ProducedTasks,
} from "./BoardRelations";
import type { BoardRelation } from "./boardPresentation";
import { boardPartition } from "./boardPresentation";

afterEach(() => {
  cleanup();
});

const columns = [
  { id: "backlog", role: "backlog", label: "Backlog" },
  { id: "doing", role: "in_progress", label: "In progress" },
  { id: "done", role: "done", label: "Done" },
] as const;

const link = (overrides: Partial<BoardRelation>): BoardRelation => ({
  id: "link-1",
  kind: "depends_on",
  direction: "depends_on",
  peer: { id: "card-2", title: "Prerequisite", column_id: "doing" },
  reason: "Needed for the plan.",
  created_at: "2026-12-30T12:00:00Z",
  ...overrides,
});

const href = (id: string) => `#/cards/${id}`;

describe("board relations", () => {
  it("shows every blocker without expansion", () => {
    render(
      <BoardBlockerStrip
        card={{
          blockers: [
            { id: "card-1", title: "Left", column_id: "doing" },
            { id: "card-2", title: "Right", column_id: "backlog" },
          ],
        }}
        cardHref={href}
      />,
    );

    const note = screen.getByRole("note");
    expect(within(note).getByText(`${ui.boardBlockedBy}:`)).toBeTruthy();
    expect(
      within(note).getByRole("link", { name: "Left" }).getAttribute("href"),
    ).toBe("#/cards/card-1");
    expect(
      within(note).getByRole("link", { name: "Right" }).getAttribute("href"),
    ).toBe("#/cards/card-2");
  });

  it("groups inverse labels, states, reasons and source selectors by keyboard", async () => {
    const user = userEvent.setup();
    render(
      <BoardLinksSection
        card={{
          relations: [
            link({
              id: "a",
              direction: "depends_on",
              reason: "Waiting on review.",
            }),
            link({
              id: "b",
              direction: "blocks",
              reason: "Needed downstream.",
              peer: { id: "card-3", title: "Dependent", column_id: "done" },
            }),
            link({
              id: "c",
              kind: "derived_from",
              direction: "produced",
              reason: "Follow-up work.",
              peer: {
                id: "card-4",
                title: "Produced card",
                column_id: "backlog",
              },
              source_result_id: "result-1",
            }),
            link({
              id: "d",
              kind: "derived_from",
              direction: "produced",
              reason: "Still running.",
              peer: {
                id: "card-5",
                title: "Pending card",
                column_id: "backlog",
              },
              source_worker_id: "worker-1",
            }),
          ],
        }}
        columns={[...columns]}
        cardHref={href}
      />,
    );

    expect(screen.queryByRole("heading", { name: "Depends on" })).toBeNull();
    await user.tab();
    expect(document.activeElement).toBe(
      screen.getByRole("button", { name: ui.boardLinksCount(4) }),
    );
    await user.keyboard("{Enter}");
    for (const label of ["Depends on", "Blocks", "Produced"]) {
      expect(screen.getByRole("heading", { name: label })).toBeTruthy();
    }
    expect(screen.getByText(ui.boardLinkColumn("In progress"))).toBeTruthy();
    expect(screen.getByText("Waiting on review.")).toBeTruthy();
    expect(screen.getByText(ui.boardLinkSourceResult)).toBeTruthy();
    expect(screen.getByText(ui.boardLinkSourceWorker)).toBeTruthy();
    expect(
      screen.getByRole("link", { name: "Produced card" }).getAttribute("href"),
    ).toBe("#/cards/card-4");
  });

  it("attributes produced tasks to their own result", () => {
    render(
      <ProducedTasks
        card={{
          relations: [
            link({
              id: "first",
              direction: "produced",
              peer: {
                id: "card-1",
                title: "First output",
                column_id: "backlog",
              },
              source_result_id: "result-1",
            }),
            link({
              id: "second",
              direction: "produced",
              peer: {
                id: "card-2",
                title: "Second output",
                column_id: "backlog",
              },
              source_result_id: "result-2",
            }),
          ],
        }}
        resultId="result-1"
        cardHref={href}
      />,
    );

    expect(
      screen.getByRole("heading", { name: ui.boardProducedTasks }),
    ).toBeTruthy();
    expect(screen.getByRole("link", { name: "First output" })).toBeTruthy();
    expect(screen.queryByRole("link", { name: "Second output" })).toBeNull();
  });

  it("omits empty groups", () => {
    const { container } = render(
      <BoardLinksSection
        card={{ relations: [] }}
        columns={[]}
        cardHref={href}
      />,
    );
    expect(container.innerHTML).toBe("");
  });

  it("stably places unblocked cards first", () => {
    const blocked = [{ id: "card-1", title: "Left", column_id: "doing" }];
    expect(
      boardPartition([
        { id: "a", blockers: blocked },
        { id: "b" },
        { id: "c", blockers: blocked },
        { id: "d" },
      ]).map((card) => card.id),
    ).toEqual(["b", "d", "a", "c"]);
  });
});
