// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { ApiError, type createApi } from "../../api/client";
import type { components } from "../../api/schema";
import type { ConnectionInfo } from "../connection/Connection";
import { DebateProgress } from "./DebateProgress";

afterEach(() => cleanup());

const connection: ConnectionInfo = {
  baseUrl: "http://localhost/v1",
  token: "",
  implementation: "test",
  version: "1.0.0",
  capabilities: ["sessions", "projects", "scenario-runs-debate"],
  active_workspace_id: "workspace-a",
};

const one = { membership_id: "one", agent_id: "helper", name: "One" };
const two = { membership_id: "two", agent_id: "helper", name: "Two" };

function scenario(
  overrides: Record<string, unknown> = {},
): components["schemas"]["ScenarioProgress"] {
  return {
    message_id: "message-1",
    phase: "waiting",
    completed_steps: 2,
    total_steps: 2,
    failure_count: 1,
    status: "running",
    result_id: null,
    debate: {
      round: 2,
      max_rounds: 3,
      ideas: [
        {
          id: "idea-1",
          author: one,
          original_text: "Pilot",
          text: "Pilot with a bound",
          introduced_round: 0,
          unexamined: false,
          status: "disputed",
          revisions: [{ round: 1, author: one, text: "Pilot with a bound" }],
        },
        {
          id: "idea-2",
          author: two,
          original_text: "Stage rollout",
          text: "Stage rollout",
          introduced_round: 0,
          unexamined: false,
          status: "withdrawn",
          revisions: [],
          withdrawal: {
            round: 1,
            actor_kind: "agent",
            actor_id: "two",
            actor_name: "Two",
            reason: "Too costly",
          },
        },
      ],
      objections: [
        {
          id: "objection-1",
          idea_id: "idea-1",
          critic: two,
          round: 1,
          argument: "Cost risk",
          criterion: "Budget",
          status: "outstanding",
          exchanges: [
            {
              round: 1,
              actor: one,
              kind: "reply",
              reason: "Addressed",
              argument: "Reuse parts",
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
              text: "How much?",
              answers: [{ author: one, text: "Ten" }],
            },
          ],
        },
      ],
      failures: ["Two seed failed."],
    },
    ...overrides,
  } as components["schemas"]["ScenarioProgress"];
}

function makeApi(postResult?: () => Promise<unknown>) {
  const api = {
    GET: vi.fn(async (path: string) => {
      if (path.endsWith("/board")) {
        return {
          data: {
            project_id: "project-1",
            columns: [],
            cards: [
              {
                id: "card-1",
                column_id: "back",
                title: "Debate",
                description: "Brief",
                taker: null,
                task_type: "debate",
              },
            ],
            transitions: [],
          },
        };
      }
      if (path.endsWith("/board/cards/{card_id}/runs")) {
        return {
          data: {
            items: [
              {
                launch_id: "launch-1",
                session_id: "session-1",
                task_type: "debate",
                created_at: "2026-01-01T00:00:00Z",
                available: true,
                scenario_status: "running",
              },
            ],
          },
        };
      }
      throw new Error(`Unexpected GET ${path}`);
    }),
    POST: vi.fn(postResult ?? (async () => ({ data: scenario() }))),
  } as unknown as ReturnType<typeof createApi>;
  return api;
}

function renderProgress(
  api: ReturnType<typeof createApi>,
  current = scenario(),
  onStop = vi.fn(),
) {
  const cache = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  return render(
    <QueryClientProvider client={cache}>
      <DebateProgress
        api={api}
        connection={connection}
        projectId="project-1"
        sessionId="session-1"
        scenario={current}
        debateSupported
        onStop={onStop}
      />
    </QueryClientProvider>,
  );
}

it("shows attributed progress, committed input and stages edits until Continue", async () => {
  let resolvePost: (value: unknown) => void = () => {};
  const pending = new Promise((resolve) => {
    resolvePost = resolve;
  });
  const api = makeApi(() => pending);
  renderProgress(api);

  expect(
    await screen.findByText(
      "Debate · round 2 of 3 · Waiting · 2/2 steps · 1 failures",
    ),
  ).toBeVisible();
  const ideas = screen.getByRole("region", { name: "Ideas" });
  expect(within(ideas).getAllByText("Pilot with a bound")).toHaveLength(2);
  expect(within(ideas).getByText("One")).toBeVisible();
  expect(within(ideas).getByText("Pilot")).toBeVisible();
  expect(within(ideas).getByText("Stage rollout")).toBeVisible();
  expect(
    within(ideas).getByText(/Withdrawn by Two \(agent\) · round 1/),
  ).toBeVisible();
  const objections = screen.getByRole("region", { name: "Objections" });
  expect(within(objections).getByText("Cost risk")).toBeVisible();
  expect(within(objections).getByText("Criterion: Budget")).toBeVisible();
  expect(within(objections).getByText(/Addressed — Reuse parts/)).toBeVisible();
  const input = screen.getByRole("region", { name: "User input" });
  expect(within(input).getByText("Use existing equipment")).toBeVisible();
  expect(within(input).getByText("How much?")).toBeVisible();
  expect(within(input).getByText(/Ten/)).toBeVisible();
  expect(screen.getByText("Two seed failed.")).toBeVisible();

  const staged = screen.getByRole("region", {
    name: "Edits for the next round",
  });
  expect(
    within(staged).getByText(
      "Edits are staged locally. Only Continue saves them.",
    ),
  ).toBeVisible();
  const continueButton = within(staged).getByRole("button", {
    name: "Continue",
  });
  expect(continueButton.closest(".final-actions")?.children).toHaveLength(1);
  expect(
    within(staged)
      .getByRole("button", { name: "Add constraint" })
      .closest(".inline-actions"),
  ).toBeTruthy();
  await waitFor(() => expect(continueButton).toBeEnabled());
  expect(api.POST).not.toHaveBeenCalled();
  fireEvent.click(
    within(staged).getByRole("checkbox", {
      name: "Close idea: Pilot with a bound",
    }),
  );
  expect(continueButton).toBeDisabled();
  fireEvent.change(
    within(staged).getByLabelText("Withdrawal reason for Pilot with a bound"),
    { target: { value: "Too risky" } },
  );
  fireEvent.click(
    within(staged).getByRole("button", { name: "Add constraint" }),
  );
  expect(continueButton).toBeDisabled();
  fireEvent.change(within(staged).getByLabelText("Constraint 1"), {
    target: { value: "  Budget cap  " },
  });
  fireEvent.click(within(staged).getByRole("button", { name: "Add question" }));
  fireEvent.change(within(staged).getByLabelText("Question 1"), {
    target: { value: "Timeline?" },
  });
  await waitFor(() => expect(continueButton).toBeEnabled());
  expect(api.POST).not.toHaveBeenCalled();

  fireEvent.click(continueButton);
  fireEvent.click(continueButton);
  await waitFor(() =>
    expect(api.POST).toHaveBeenCalledWith(
      "/workspaces/{workspace_id}/projects/{project_id}/board/cards/{card_id}/runs/{launch_id}/debate/continue",
      {
        params: {
          path: {
            workspace_id: "workspace-a",
            project_id: "project-1",
            card_id: "card-1",
            launch_id: "launch-1",
          },
        },
        body: {
          round: 2,
          closures: [{ idea_id: "idea-1", reason: "Too risky" }],
          constraints: ["Budget cap"],
          questions: ["Timeline?"],
        },
      },
    ),
  );
  expect(api.POST).toHaveBeenCalledTimes(1);
  expect(continueButton).toBeDisabled();
  resolvePost({ data: scenario() });
  await waitFor(() => expect(api.POST).toHaveBeenCalledTimes(1));
});

it("drops unsaved edits on reload and keeps committed input from the snapshot", async () => {
  const api = makeApi();
  renderProgress(api);
  const staged = await screen.findByRole("region", {
    name: "Edits for the next round",
  });
  fireEvent.click(
    within(staged).getByRole("checkbox", {
      name: "Close idea: Pilot with a bound",
    }),
  );
  fireEvent.change(
    within(staged).getByLabelText("Withdrawal reason for Pilot with a bound"),
    { target: { value: "Unsaved" } },
  );
  fireEvent.click(
    within(staged).getByRole("button", { name: "Add constraint" }),
  );
  fireEvent.change(within(staged).getByLabelText("Constraint 1"), {
    target: { value: "Unsaved constraint" },
  });
  expect(api.POST).not.toHaveBeenCalled();
  cleanup();

  renderProgress(makeApi());
  const reloaded = await screen.findByRole("region", {
    name: "Edits for the next round",
  });
  expect(
    within(reloaded).getByRole("checkbox", {
      name: "Close idea: Pilot with a bound",
    }),
  ).not.toBeChecked();
  expect(within(reloaded).queryByLabelText("Constraint 1")).toBeNull();
  expect(
    within(screen.getByRole("region", { name: "User input" })).getByText(
      "Use existing equipment",
    ),
  ).toBeVisible();
});

it("explains conflicts, refreshes the session and allows corrected retry", async () => {
  let conflict = true;
  const post = vi.fn(async () => {
    if (conflict) {
      throw new ApiError(409, {
        type: "about:blank",
        title: "Conflict",
        status: 409,
        code: "project_board_debate_conflict",
      });
    }
    return {
      data: scenario({
        phase: "critique",
        debate: { ...scenario().debate, round: 3 },
      }),
    };
  });
  const api = makeApi(post);
  renderProgress(api);
  const staged = await screen.findByRole("region", {
    name: "Edits for the next round",
  });
  const continueButton = within(staged).getByRole("button", {
    name: "Continue",
  });
  await waitFor(() => expect(continueButton).toBeEnabled());
  fireEvent.click(continueButton);
  expect(await screen.findByRole("alert")).toHaveTextContent(
    "The Debate changed before it could be continued. The round was refreshed.",
  );
  expect(api.GET).toHaveBeenCalledWith(
    "/workspaces/{workspace_id}/projects/{project_id}/board",
    {
      params: {
        path: { workspace_id: "workspace-a", project_id: "project-1" },
      },
    },
  );
  conflict = false;
  fireEvent.click(continueButton);
  await waitFor(() => expect(api.POST).toHaveBeenCalledTimes(2));
});

it("offers Stop while running and hides staged edits after cancellation", async () => {
  const onStop = vi.fn();
  renderProgress(makeApi(), scenario(), onStop);
  fireEvent.click(await screen.findByRole("button", { name: "Stop" }));
  expect(onStop).toHaveBeenCalledTimes(1);
  cleanup();

  renderProgress(makeApi(), scenario({ status: "cancelled" }));
  expect(await screen.findByText("Debate run stopped.")).toBeVisible();
  expect(screen.queryByRole("button", { name: "Continue" })).toBeNull();
  expect(screen.queryByRole("button", { name: "Stop" })).toBeNull();
  expect(
    screen.queryByRole("region", { name: "Edits for the next round" }),
  ).toBeNull();
});
