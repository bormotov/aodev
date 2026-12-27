// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, screen, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import type { createApi } from "../../api/client";
import type { components } from "../../api/schema";
import { ScenarioResult } from "./ScenarioResult";

afterEach(() => cleanup());

function renderResult(
  result: components["schemas"]["ProjectBoardResult"],
  kindHint?: "ideas" | "review" | "debate",
) {
  const api = {
    GET: vi.fn().mockResolvedValue({ data: result }),
  } as unknown as ReturnType<typeof createApi>;
  render(
    <QueryClientProvider client={new QueryClient()}>
      <ScenarioResult
        api={api}
        workspaceId="workspace"
        projectId="project"
        resultId={result.id}
        kindHint={kindHint}
      />
    </QueryClientProvider>,
  );
  return api;
}

it("separates open disagreements and accepted risks with attribution and replies", async () => {
  const result: components["schemas"]["ProjectBoardResult"] = {
    id: "review-result",
    card_id: "card",
    launch_id: "launch",
    created_at: "2026-01-01T00:00:00Z",
    kind: "review",
    title: "Launch review",
    failures: ["Reviewer missed a reply."],
    options: [],
    unscored_option_ids: [],
    review: {
      holder: { membership_id: "holder", agent_id: "writer", name: "Holder" },
      rounds: 2,
      draft: "Final reviewed draft.",
      open_disagreement_ids: ["open"],
      accepted_risk_ids: ["accepted"],
      threads: [
        {
          id: "accepted",
          author: {
            membership_id: "one",
            agent_id: "helper",
            name: "Reviewer One",
          },
          round: 1,
          classification: "blocking",
          text: "Unbounded retry",
          replies: [
            { round: 1, text: "Retry remains for now." },
            { round: 2, text: "Still needs a cap." },
          ],
          decision: {
            outcome: "accepted_risk",
            actor_id: "local-human",
            actor_name: "User",
            round: 1,
          },
        },
        {
          id: "open",
          author: {
            membership_id: "two",
            agent_id: "helper",
            name: "Reviewer Two",
          },
          round: 2,
          classification: "blocking",
          text: "Missing rollback plan",
          replies: [{ round: 2, text: "Partially addressed." }],
        },
        {
          id: "suggestion",
          author: {
            membership_id: "one",
            agent_id: "helper",
            name: "Reviewer One",
          },
          round: 2,
          classification: "suggestion",
          text: "Polish headings",
          replies: [{ round: 2, text: "Polished." }],
          decision: {
            outcome: "resolved",
            actor_id: "one",
            actor_name: "Reviewer One",
            round: 2,
          },
        },
      ],
    },
  };
  renderResult(result, "review");

  expect(
    await screen.findByRole("heading", { name: "Launch review" }),
  ).toBeVisible();
  expect(screen.getByText("Draft holder: Holder · 2 rounds")).toBeVisible();
  expect(screen.getByText("Final reviewed draft.")).toBeVisible();
  expect(screen.getByText("Reviewer missed a reply.")).toBeVisible();

  const disagreements = screen.getByRole("region", {
    name: "Open disagreements",
  });
  expect(
    within(disagreements).getByText("Missing rollback plan"),
  ).toBeVisible();
  expect(within(disagreements).queryByText("Unbounded retry")).toBeNull();
  expect(
    within(disagreements)
      .getByText("Reviewer Two")
      .closest(".review-thread-meta"),
  ).toHaveTextContent("Reviewer Two · Blocking · Round 2");
  expect(within(disagreements).getByText("Partially addressed.")).toBeVisible();
  const risks = screen.getByRole("region", { name: "Accepted risks" });
  expect(within(risks).getByText("Unbounded retry")).toBeVisible();
  expect(within(risks).getByText("Still needs a cap.")).toBeVisible();
  expect(
    within(risks).getByText("Accepted risk by User · round 1"),
  ).toBeVisible();

  const other = screen.getByRole("region", {
    name: "Suggestions and resolved comments",
  });
  expect(within(other).getByText("Polish headings")).toBeVisible();
  expect(
    within(other).getByText("Resolved by Reviewer One · round 2"),
  ).toBeVisible();
});

it("renders a legacy result without a kind as Ideas unchanged", async () => {
  const result: components["schemas"]["ProjectBoardResult"] = {
    id: "ideas-result",
    card_id: "card",
    launch_id: "launch",
    created_at: "2026-01-01T00:00:00Z",
    failures: [],
    unscored_option_ids: [],
    options: [
      {
        id: "pilot",
        text: "Pilot the rollout",
        rank: 1,
        vote_count: 2,
        mean: 4,
        minimum: 3,
        maximum: 5,
        originals: [],
        authors: [{ membership_id: "one", agent_id: "writer", name: "Morgan" }],
        objections: [],
      },
    ],
  };
  renderResult(result);

  expect(
    await screen.findByRole("heading", { name: "#1 · Pilot the rollout" }),
  ).toBeVisible();
  expect(screen.getByText("Morgan")).toBeVisible();
  expect(screen.getByText("Mean 4 · Range 3–5 · 2 votes")).toBeVisible();
  expect(
    screen.queryByRole("region", { name: "Open disagreements" }),
  ).toBeNull();
  expect(screen.queryByRole("region", { name: "Accepted risks" })).toBeNull();
  expect(screen.queryByText("Final draft")).toBeNull();
});

it("renders Debate survivors, withdrawals, disputes, user input and failures", async () => {
  const one = {
    membership_id: "one",
    agent_id: "helper",
    name: "One",
  };
  const two = {
    membership_id: "two",
    agent_id: "helper",
    name: "Two",
  };
  const result: components["schemas"]["ProjectBoardResult"] = {
    id: "debate-result",
    card_id: "card",
    launch_id: "launch",
    created_at: "2026-01-01T00:00:00Z",
    kind: "debate",
    title: "Architecture debate",
    failures: ["One verdict failed."],
    options: [],
    unscored_option_ids: [],
    debate: {
      rounds: 2,
      stop_reason: "round_limit",
      survivors: [
        {
          id: "idea-1",
          author: one,
          original_text: "Single queue",
          text: "Single queue with a bound",
          introduced_round: 0,
          unexamined: false,
          status: "disputed",
          revisions: [
            { round: 1, author: one, text: "Single queue with a bound" },
          ],
        },
        {
          id: "idea-3",
          author: two,
          original_text: "Phased rollout",
          text: "Phased rollout",
          introduced_round: 2,
          unexamined: true,
          status: "open",
          revisions: [],
        },
      ],
      withdrawals: [
        {
          id: "idea-2",
          author: two,
          original_text: "Dedicated queue",
          text: "Dedicated queue",
          introduced_round: 0,
          unexamined: false,
          status: "withdrawn",
          revisions: [],
          withdrawal: {
            round: 1,
            actor_kind: "agent",
            actor_id: "two",
            actor_name: "Two",
            reason: "Too costly to maintain",
          },
        },
      ],
      disputes: ["objection-1"],
      objections: [
        {
          id: "objection-1",
          idea_id: "idea-1",
          critic: two,
          round: 1,
          argument: "Contention risk",
          criterion: "Bound queue latency",
          status: "outstanding",
          exchanges: [
            {
              round: 1,
              actor: one,
              kind: "reply",
              reason: "Latency is bounded.",
              argument: "Queue has a hard timeout.",
            },
            {
              round: 2,
              actor: two,
              kind: "disputed",
              reason: "No measurement.",
              argument: null,
            },
          ],
        },
      ],
      user_input: [
        {
          round: 1,
          actor_id: "local-human",
          actor_name: "User",
          constraints: ["Use existing equipment"],
          questions: [
            {
              id: "question-1-1",
              text: "How much will it cost?",
              answers: [{ author: one, text: "Ten units." }],
            },
          ],
        },
      ],
    },
  };
  renderResult(result, "debate");

  expect(
    await screen.findByRole("heading", { name: "Architecture debate" }),
  ).toBeVisible();
  expect(
    screen.getByText("2 rounds · Stopped at the round limit."),
  ).toBeVisible();
  expect(screen.getByText("One verdict failed.")).toBeVisible();
  const survivors = screen.getByRole("region", {
    name: "Surviving ideas",
  });
  expect(
    within(survivors).getAllByText("Single queue with a bound"),
  ).toHaveLength(2);
  expect(within(survivors).getByText("Phased rollout")).toBeVisible();
  expect(within(survivors).getByText("Single queue")).toBeVisible();
  expect(
    within(survivors).getByText(
      "Added in the final round and not yet examined.",
    ),
  ).toBeVisible();
  const withdrawals = screen.getByRole("region", { name: "Withdrawals" });
  expect(
    within(withdrawals).getByText(/Withdrawn by Two \(agent\) · round 1/),
  ).toBeVisible();
  expect(
    within(withdrawals).getByText(/Reason: Too costly to maintain/),
  ).toBeVisible();
  const disputes = screen.getByRole("region", { name: "Open disputes" });
  expect(within(disputes).getByText("Contention risk")).toBeVisible();
  expect(
    within(disputes).getByText("Criterion: Bound queue latency"),
  ).toBeVisible();
  expect(
    within(disputes).getByText(
      /Latency is bounded\. — Queue has a hard timeout\./,
    ),
  ).toBeVisible();
  expect(within(disputes).getByText(/No measurement\./)).toBeVisible();
  const input = screen.getByRole("region", { name: "User input" });
  expect(within(input).getByText("Use existing equipment")).toBeVisible();
  expect(within(input).getByText("How much will it cost?")).toBeVisible();
  expect(within(input).getByText(/Ten units\./)).toBeVisible();
});
