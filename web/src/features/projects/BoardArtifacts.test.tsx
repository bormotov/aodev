// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";
import { cleanup, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it } from "vitest";
import type { OpenSpecSelection } from "../../app/routes";
import { text as ui } from "../../strings";
import {
  BoardArtifactsSection,
  BoardResultArtifacts,
  boardArtifactGroups,
  boardArtifactSelection,
} from "./BoardArtifacts";
import type { BoardArtifact } from "./boardPresentation";

afterEach(() => {
  cleanup();
});

const artifact = (overrides: Partial<BoardArtifact>): BoardArtifact => ({
  id: "link-1",
  kind: "openspec",
  reference: {
    change: "add-greeting",
    archived: false,
    artifact: "tasks",
    section: "2",
  },
  created_at: "2026-12-10T12:00:00Z",
  status: "available",
  ...overrides,
});

const href = (selection: OpenSpecSelection) =>
  `#/openspec/${selection.changeName}/${selection.archived ? "archive" : "current"}/${
    selection.artifact ?? ""
  }/${selection.section ?? selection.capability ?? ""}`;

describe("board artifacts", () => {
  it("groups by exact change identity and keeps server order", () => {
    const groups = boardArtifactGroups([
      artifact({ id: "a" }),
      artifact({
        id: "b",
        reference: {
          change: "other",
          archived: true,
          artifact: "design",
        },
      }),
      artifact({ id: "c" }),
      artifact({
        id: "d",
        reference: {
          change: "other",
          archived: false,
          artifact: "proposal",
        },
      }),
    ]);

    expect(groups.map((group) => group.key)).toEqual([
      "current:add-greeting",
      "archive:other",
      "current:other",
    ]);
    expect(groups[0].items.map((item) => item.id)).toEqual(["a", "c"]);
  });

  it("builds one exact selection from the canonical reference", () => {
    expect(
      boardArtifactSelection({
        change: "2026-12-20-add-greeting",
        archived: true,
        artifact: "specs",
        capability: "greeting",
      }),
    ).toEqual({
      changeName: "2026-12-20-add-greeting",
      archived: true,
      artifact: "specs",
      capability: "greeting",
    });
    expect(
      boardArtifactSelection({
        change: "add-greeting",
        archived: false,
      }),
    ).toEqual({ changeName: "add-greeting" });
  });

  it("expands by keyboard and links available targets to their exact route", async () => {
    const user = userEvent.setup();
    render(
      <BoardArtifactsSection
        artifacts={[artifact({ section_heading: "2. Verify greeting" })]}
        openspecHref={href}
      />,
    );

    expect(screen.queryByRole("heading", { name: /add-greeting/ })).toBeNull();
    await user.tab();
    expect(document.activeElement).toBe(
      screen.getByRole("button", { name: ui.boardArtifactsCount(1) }),
    );
    await user.keyboard("{Enter}");

    expect(
      screen.getByRole("link", { name: /Tasks · 2\. Verify greeting/ }),
    ).toHaveAttribute("href", "#/openspec/add-greeting/current/tasks/2");
  });

  it("falls back to the section key without a heading", async () => {
    const user = userEvent.setup();
    render(
      <BoardArtifactsSection artifacts={[artifact({})]} openspecHref={href} />,
    );
    await user.click(
      screen.getByRole("button", { name: ui.boardArtifactsCount(1) }),
    );
    expect(
      screen.getByRole("link", {
        name: new RegExp(ui.boardArtifactSection("2")),
      }),
    ).toBeTruthy();
  });

  it("shows archived, unavailable and ambiguous targets without a wrong link", async () => {
    const user = userEvent.setup();
    render(
      <BoardArtifactsSection
        artifacts={[
          artifact({
            id: "moved",
            reference: {
              change: "2026-12-20-add-greeting",
              archived: true,
              artifact: "tasks",
            },
            status: "available",
          }),
          artifact({ id: "broken", status: "unavailable" }),
          artifact({ id: "unsure", status: "ambiguous" }),
        ]}
        openspecHref={href}
      />,
    );
    await user.click(
      screen.getByRole("button", { name: ui.boardArtifactsCount(3) }),
    );

    const archived = screen
      .getAllByRole("heading", { name: /add-greeting/ })
      .find(
        (heading) =>
          heading.getAttribute("title") === "2026-12-20-add-greeting",
      );
    expect(archived).toBeTruthy();
    expect(
      screen.getByRole("link", { name: /add-greeting.*Archived/ }),
    ).toHaveAttribute(
      "href",
      "#/openspec/2026-12-20-add-greeting/archive/tasks/",
    );
    expect(
      screen.getAllByText(ui.boardArtifactArchived).length,
    ).toBeGreaterThan(0);
    expect(screen.getByText(ui.boardArtifactStatusUnavailable)).toBeTruthy();
    expect(screen.getByText(ui.boardArtifactStatusAmbiguous)).toBeTruthy();
    expect(screen.getAllByRole("link")).toHaveLength(1);
  });

  it("lists a result's outputs inside its expanded entry", () => {
    render(
      <BoardResultArtifacts
        artifacts={[
          artifact({
            id: "output",
            reason: "Verification checklist.",
            reference: {
              change: "add-greeting",
              archived: false,
              artifact: "tasks",
              section: "2",
            },
          }),
        ]}
        openspecHref={href}
      />,
    );

    expect(
      screen.getByRole("heading", { name: ui.boardResultArtifacts }),
    ).toBeTruthy();
    expect(screen.getByRole("link", { name: /Tasks/ })).toHaveAttribute(
      "href",
      "#/openspec/add-greeting/current/tasks/2",
    );
    expect(screen.getByText("Verification checklist.")).toBeTruthy();
  });

  it("renders nothing for an empty owner", () => {
    const { container } = render(
      <>
        <BoardArtifactsSection artifacts={[]} openspecHref={href} />
        <BoardResultArtifacts artifacts={undefined} openspecHref={href} />
      </>,
    );
    expect(container.innerHTML).toBe("");
  });
});
