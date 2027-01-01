import { fileURLToPath } from "node:url";
import {
  type APIRequestContext,
  expect,
  type Page,
  test,
} from "@playwright/test";

import { AUTH, seedAgent } from "./helpers";

const MERGE_PATCH = {
  ...AUTH,
  "Content-Type": "application/merge-patch+json",
};

interface ArtifactReference {
  change: string;
  archived: boolean;
  artifact?: string;
  capability?: string;
  section?: string;
}

interface BoardArtifact {
  id: string;
  reference: ArtifactReference;
  status: "available" | "unavailable" | "ambiguous";
  section_heading?: string | null;
}

interface BoardCardRead {
  id: string;
  result_count?: number | null;
  output_artifact_count?: number | null;
  linked_session_count?: number | null;
  input_artifacts?: BoardArtifact[];
  recent_results?: { id: string; summary_excerpt?: string | null }[];
  recent_output_artifacts?: { result_id: string; artifact: BoardArtifact }[];
}

async function getJson<T>(
  request: APIRequestContext,
  path: string,
): Promise<T> {
  const response = await request.get(path, { headers: AUTH });
  expect(response.ok(), await response.text()).toBeTruthy();
  return (await response.json()) as T;
}

async function postJson<T>(
  request: APIRequestContext,
  path: string,
  data: object,
  expectedStatus = 200,
): Promise<T> {
  const response = await request.post(path, { headers: AUTH, data });
  expect(response.status(), await response.text()).toBe(expectedStatus);
  return (await response.json()) as T;
}

function openspecArtifact(
  artifact: string,
  selector: { capability?: string; section?: string } = {},
) {
  return {
    kind: "openspec",
    reference: {
      change: "add-greeting",
      archived: false,
      artifact,
      ...selector,
    },
    reason: `Published the ${artifact} evidence.`,
  };
}

async function signIn(page: Page) {
  await page.goto("/#token=e2e-secret");
  await page.waitForURL((url) => !url.hash.startsWith("#token="));
}

/** Submit one command turn on the conformance backend and wait for it to settle. */
async function sendTurn(
  request: APIRequestContext,
  sessionId: string,
  text: string,
) {
  // The v2 command-input route treats a leading // as a literal escape, exactly
  // like the chat composer, so the backend receives /board-... text.
  const response = await request.post(`/v2/sessions/${sessionId}/turns`, {
    headers: AUTH,
    data: { text },
  });
  expect(response.status(), await response.text()).toBe(202);
  await expect
    .poll(
      async () =>
        (
          await getJson<{ active_turn_id: string | null }>(
            request,
            `/v1/sessions/${sessionId}`,
          )
        ).active_turn_id,
      { timeout: 30_000 },
    )
    .toBeNull();
}

async function takeWorker(
  request: APIRequestContext,
  workspaceId: string,
  projectId: string,
  cardId: string,
): Promise<string> {
  const receipt = await postJson<{ worker: { id: string } }>(
    request,
    `/v2/workspaces/${workspaceId}/projects/${projectId}/board/cards/${cardId}/take`,
    { request_id: crypto.randomUUID() },
  );
  return receipt.worker.id;
}

async function finishThroughAgent(
  request: APIRequestContext,
  sessionId: string,
  cardId: string,
  workerId: string,
  summary: string,
  artifacts: object[] = [],
) {
  const command: Record<string, unknown> = {
    card_id: cardId,
    worker_id: workerId,
    summary,
  };
  if (artifacts.length) command.artifacts = artifacts;
  await sendTurn(
    request,
    sessionId,
    `//board-finish ${JSON.stringify(command)}`,
  );
}

function escapeRegExp(value: string) {
  return value.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
}

test("keeps both collection disclosures independent and navigates from previews", async ({
  page,
  request,
}) => {
  const info = await getJson<{
    active_workspace_id: string;
    capabilities: string[];
  }>(request, "/v1/info");
  expect(info.capabilities).toContain("task-result-history");
  expect(info.capabilities).toContain("task-artifact-references");
  const workspaceId = info.active_workspace_id;
  const collection = `/v1/workspaces/${workspaceId}/projects`;
  const suffix = `${Date.now()}-${Math.random().toString(36).slice(2, 7)}`;

  const project = await postJson<{ id: string }>(
    request,
    collection,
    { name: `Collection previews ${suffix}`, directory: "openspec-fixture" },
    201,
  );
  const projectPath = `${collection}/${project.id}`;
  const enabled = await request.patch(projectPath, {
    headers: MERGE_PATCH,
    data: { board_enabled: true, openspec_enabled: true },
  });
  expect(enabled.ok(), await enabled.text()).toBeTruthy();
  const board = `${projectPath}/board`;
  const cardPath = `${board}/cards`;
  const title = `Collection previews ${suffix}`;
  const card = await postJson<{ id: string }>(
    request,
    cardPath,
    {
      creation_id: crypto.randomUUID(),
      title,
      description: "Inspect the collection previews.",
      task_type: "task",
    },
    201,
  );
  const cardDetail = `${cardPath}/${card.id}`;
  const agent = await seedAgent(request, `Collection writer ${suffix}`);
  const session = await postJson<{ id: string }>(
    request,
    "/v1/sessions",
    { project_id: project.id, agent_id: agent.id },
    201,
  );

  // Keep an input artifact on the card so outputs stay a separate collection.
  await sendTurn(
    request,
    session.id,
    `//board-attach ${JSON.stringify({
      card_id: card.id,
      artifact: {
        kind: "openspec",
        reference: {
          change: "add-greeting",
          archived: false,
          artifact: "proposal",
        },
        reason: "Input evidence for the card.",
      },
    })}`,
  );
  await expect
    .poll(
      async () =>
        (await getJson<BoardCardRead>(request, cardDetail)).input_artifacts
          ?.length ?? 0,
    )
    .toBe(1);

  const oldestSummary = "Published four OpenSpec outputs";
  const newerSummaries = [
    "Second result without outputs",
    "Third result without outputs",
    "Newest result without outputs",
  ];
  const outputs = [
    openspecArtifact("proposal"),
    openspecArtifact("design"),
    openspecArtifact("specs", { capability: "greeting" }),
    openspecArtifact("tasks", { section: "1" }),
  ];

  // Link one conversation so the shared Sessions row renders beside Results.
  const linked = await request.post(
    `/v2/workspaces/${workspaceId}/projects/${project.id}/board/cards/${card.id}/take-into-chat`,
    {
      headers: AUTH,
      data: { session_id: session.id, request_id: crypto.randomUUID() },
    },
  );
  expect(linked.status(), await linked.text()).toBe(202);
  await expect
    .poll(
      async () =>
        (await getJson<BoardCardRead>(request, cardDetail))
          .linked_session_count ?? 0,
    )
    .toBe(1);
  await expect
    .poll(
      async () =>
        (
          await getJson<{ active_turn_id: string | null }>(
            request,
            `/v1/sessions/${session.id}`,
          )
        ).active_turn_id,
    )
    .toBeNull();

  // The oldest result owns every output; three newer results have none.
  await finishThroughAgent(
    request,
    session.id,
    card.id,
    await takeWorker(request, workspaceId, project.id, card.id),
    oldestSummary,
    outputs,
  );
  for (const summary of newerSummaries) {
    await finishThroughAgent(
      request,
      session.id,
      card.id,
      await takeWorker(request, workspaceId, project.id, card.id),
      summary,
    );
  }
  await expect
    .poll(async () => {
      const current = await getJson<BoardCardRead>(request, cardDetail);
      return {
        results: current.result_count,
        outputs: current.output_artifact_count,
        sheets: current.recent_results?.length,
        paperclips: current.recent_output_artifacts?.length,
      };
    })
    .toEqual({ results: 4, outputs: 4, sheets: 3, paperclips: 3 });

  await page.setViewportSize({ width: 1280, height: 900 });
  await signIn(page);
  const cardHash = `#/projects/${project.id}/board/cards/${card.id}`;
  await page.goto(`/${cardHash}`);
  const article = page.getByRole("article", { name: title });
  await expect(article).toBeVisible();
  const results = article.getByRole("region", {
    name: "Results",
    exact: true,
  });
  const label = results.getByRole("button", { name: "Results" });
  await expect(label).toBeVisible();
  await expect(label).toHaveAttribute("title", "Results (4)");

  // Three sheets and three paperclips, each group with its own + control.
  await expect(results.getByRole("button", { name: / · / })).toHaveCount(3);
  for (const summary of newerSummaries) {
    await expect(results.getByRole("button", { name: summary })).toHaveCount(1);
  }
  await expect(
    results.getByRole("button", { name: oldestSummary }),
  ).toHaveCount(0);
  const textOverflow = results.getByRole("button", {
    name: "Show result texts (+1)",
  });
  const outputOverflow = results.getByRole("button", {
    name: "Show output artifacts (+1)",
  });
  await expect(textOverflow).toHaveCount(1);
  await expect(outputOverflow).toHaveCount(1);
  await expect(results.getByRole("link")).toHaveCount(3);

  // Sessions shares the same label-and-group treatment with a chat icon.
  const sessionsLabel = article.getByRole("button", { name: "Sessions" });
  await expect(sessionsLabel).toHaveAttribute("title", "Sessions (1)");
  await expect(article.locator(".board-session-preview")).toHaveCount(1);

  // One + opens only its list; both can stay open; closing one keeps the other.
  await textOverflow.click();
  const textList = results.getByRole("region", {
    name: "Result texts",
    exact: true,
  });
  await expect(textList).toBeVisible();
  await expect(textOverflow).toHaveAttribute("aria-expanded", "true");
  await expect(outputOverflow).toHaveAttribute("aria-expanded", "false");
  await expect(
    results.getByRole("region", { name: "Output artifacts", exact: true }),
  ).toHaveCount(0);
  await expect(textList.getByRole("listitem")).toHaveCount(4);
  for (const summary of [oldestSummary, ...newerSummaries]) {
    await expect(textList.getByText(summary, { exact: true })).toBeVisible();
  }
  await expect(textList.getByText("End of results.")).toBeVisible();

  await outputOverflow.click();
  const outputList = results.getByRole("region", {
    name: "Output artifacts",
    exact: true,
  });
  await expect(outputList).toBeVisible();
  await expect(outputOverflow).toHaveAttribute("aria-expanded", "true");
  await expect(textList).toBeVisible();
  await expect(outputList.getByRole("link")).toHaveCount(4);

  await textOverflow.click();
  await expect(textOverflow).toHaveAttribute("aria-expanded", "false");
  await expect(
    results.getByRole("region", { name: "Result texts", exact: true }),
  ).toHaveCount(0);
  await expect(outputList).toBeVisible();
  await outputOverflow.click();
  await expect(outputOverflow).toHaveAttribute("aria-expanded", "false");
  await expect(
    results.getByRole("region", { name: "Output artifacts", exact: true }),
  ).toHaveCount(0);

  // A sheet opens the full history focused on exactly that result.
  const newestSummary = newerSummaries[2];
  await results.getByRole("button", { name: newestSummary }).click();
  await expect(label).toHaveAttribute("aria-expanded", "true");
  await expect(
    results.getByRole("listitem").filter({ hasText: newestSummary }),
  ).toBeFocused();
  await label.click();
  await expect(label).toHaveAttribute("aria-expanded", "false");
  await expect(label).toBeFocused();

  // An available paperclip opens the exact OpenSpec selection; Back restores the board.
  await outputOverflow.click();
  await expect(outputList).toBeVisible();
  const paperclips = await outputList.getByRole("link").evaluateAll((nodes) =>
    nodes.map((node) => ({
      name: node.getAttribute("aria-label") ?? "",
      href: node.getAttribute("href") ?? "",
    })),
  );
  expect(paperclips).toHaveLength(4);
  const target =
    paperclips.find((link) => link.href.includes("/tasks/")) ??
    paperclips.find((link) => link.href.includes("/specs/")) ??
    paperclips[0];
  expect(target.name, "paperclip has an accessible name").toBeTruthy();
  await outputList
    .getByRole("link", { name: target.name, exact: true })
    .click();
  await expect(page).toHaveURL(new RegExp(`${escapeRegExp(target.href)}$`));

  const openspec = page.getByRole("region", {
    name: "OpenSpec",
    exact: true,
  });
  await expect(openspec).toBeVisible();
  const segments = target.href.split("/openspec/")[1]?.split("/") ?? [];
  const artifactId = segments[2];
  const artifactLabels: Record<string, string> = {
    proposal: "Proposal",
    design: "Design",
    tasks: "Tasks",
    specs: "Specs",
  };
  await expect(
    openspec.getByRole("tab", {
      name: new RegExp(`^${artifactLabels[artifactId]}`),
    }),
  ).toHaveAttribute("aria-selected", "true");
  await expect(openspec.getByRole("tabpanel")).toBeVisible();
  const documentText: Record<string, string> = {
    proposal: "Add a greeting.",
    design: "Greet on startup.",
  };
  if (documentText[artifactId]) {
    await expect(openspec.getByText(documentText[artifactId])).toBeVisible();
  } else if (artifactId === "tasks") {
    const sectionHeading =
      segments[3] === "1" ? "1. Implement" : (segments[3] ?? "");
    await expect(
      openspec
        .getByRole("navigation", { name: "Sections" })
        .getByRole("link", { name: sectionHeading, exact: true }),
    ).toHaveAttribute("aria-current", "location");
    await expect(
      openspec.getByRole("heading", { name: sectionHeading }),
    ).toBeInViewport();
  } else if (artifactId === "specs" && segments[3]) {
    await expect(
      openspec.getByRole("button", { name: segments[3], exact: true }),
    ).toHaveAttribute("aria-pressed", "true");
  }

  await page.goBack();
  await expect(page).toHaveURL(new RegExp(`${escapeRegExp(cardHash)}$`));
  await expect(page.getByRole("article", { name: title })).toBeVisible();

  await page.screenshot({
    path: fileURLToPath(
      new URL(
        "../screenshots/board-collection-previews-project-wide.png",
        import.meta.url,
      ),
    ),
    fullPage: true,
  });

  // The compact session board keeps both groups together at a narrow width.
  await page.setViewportSize({ width: 420, height: 800 });
  await page.goto(`/#/sessions/${session.id}/panel/board/cards/${card.id}`);
  const panel = page.getByRole("tabpanel", { name: "Board" });
  const compactCard = panel.getByRole("article");
  await expect(
    compactCard.getByRole("heading", { name: title, level: 2 }),
  ).toBeVisible();
  const compactResults = compactCard.getByRole("region", {
    name: "Results",
    exact: true,
  });
  await expect(compactResults.getByRole("button", { name: / · / })).toHaveCount(
    3,
  );
  await expect(
    compactResults.getByRole("button", { name: "Show result texts (+1)" }),
  ).toHaveCount(1);
  await expect(
    compactResults.getByRole("button", { name: "Show output artifacts (+1)" }),
  ).toHaveCount(1);
  await expect(compactResults.getByRole("link")).toHaveCount(3);
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth),
  ).toBeLessThanOrEqual(420);
  await page.screenshot({
    path: fileURLToPath(
      new URL(
        "../screenshots/board-collection-previews-session-narrow.png",
        import.meta.url,
      ),
    ),
    fullPage: true,
  });
});
