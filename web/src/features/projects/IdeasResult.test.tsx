// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import type { createApi } from "../../api/client";
import type { components } from "../../api/schema";
import { IdeasResult } from "./IdeasResult";

it("renders authors, ties, objections and an unscored option", async () => {
  const scored = {
    text: "Pilot",
    rank: 1,
    vote_count: 2,
    mean: 3,
    minimum: 1,
    maximum: 5,
    originals: ["Pilot first", "Try a pilot"],
    authors: [{ membership_id: "one", agent_id: "writer", name: "Morgan" }],
    objections: ["Needs more time"],
  };
  const result: components["schemas"]["ProjectBoardResult"] = {
    id: "result",
    card_id: "card",
    launch_id: "launch",
    created_at: "2026-01-01T00:00:00Z",
    failures: ["No eligible voters for the shared idea."],
    unscored_option_ids: ["shared"],
    options: [
      { ...scored, id: "pilot" },
      { ...scored, text: "Stage rollout", id: "stage" },
      {
        ...scored,
        text: "Shared idea",
        id: "shared",
        rank: null,
        vote_count: 0,
        mean: null,
        minimum: null,
        maximum: null,
        objections: [],
      },
    ],
  };
  const api = {
    GET: vi.fn().mockResolvedValue({ data: result }),
  } as unknown as ReturnType<typeof createApi>;
  render(
    <QueryClientProvider client={new QueryClient()}>
      <IdeasResult
        api={api}
        workspaceId="workspace"
        projectId="project"
        resultId="result"
      />
    </QueryClientProvider>,
  );
  expect(
    await screen.findByRole("heading", { name: "#1 · Pilot" }),
  ).toBeVisible();
  expect(
    screen.getByRole("heading", { name: "#1 · Stage rollout" }),
  ).toBeVisible();
  expect(
    screen.getByRole("heading", { name: "Unscored · Shared idea" }),
  ).toBeVisible();
  expect(screen.getAllByText("Morgan")).toHaveLength(3);
  expect(screen.getAllByText("Needs more time")).toHaveLength(2);
  expect(screen.getAllByText("Mean 3 · Range 1–5 · 2 votes")).toHaveLength(2);
});
