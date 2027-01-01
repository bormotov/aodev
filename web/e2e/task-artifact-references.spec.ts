import {
  type APIRequestContext,
  expect,
  type Page,
  test,
} from "@playwright/test";

import { AUTH, resetSessions, seedAgent } from "./helpers";

interface Project {
  id: string;
  name: string;
}

interface Session {
  id: string;
}

interface Artifact {
  id: string;
  reference: {
    change: string;
    archived: boolean;
    artifact?: string;
    section?: string;
  };
}

interface BoardCard {
  id: string;
  title: string;
  input_artifacts?: Artifact[];
}

async function postJson<T>(
  request: APIRequestContext,
  path: string,
  data: object,
): Promise<T> {
  const response = await request.post(path, { headers: AUTH, data });
  expect(response.ok(), await response.text()).toBeTruthy();
  return (await response.json()) as T;
}

async function setup(request: APIRequestContext, label: string) {
  const info = (await (
    await request.get("/v1/info", { headers: AUTH })
  ).json()) as { active_workspace_id: string; capabilities: string[] };
  expect(info.capabilities).toContain("task-artifact-references");
  const workspace = info.active_workspace_id;
  const collection = `/v1/workspaces/${workspace}/projects`;
  const suffix = `${Date.now()}-${Math.random().toString(36).slice(2, 7)}`;
  const project = await postJson<Project>(request, collection, {
    name: `${label} ${suffix}`,
    directory: "openspec-fixture",
  });
  const projectPath = `${collection}/${project.id}`;
  const enabled = await request.patch(projectPath, {
    headers: { ...AUTH, "Content-Type": "application/merge-patch+json" },
    data: { board_enabled: true, openspec_enabled: true },
  });
  expect(enabled.ok(), await enabled.text()).toBeTruthy();
  const agent = await seedAgent(request, `${label} writer ${suffix}`);
  const boardPath = `${projectPath}/board`;
  const card = await postJson<BoardCard>(request, `${boardPath}/cards`, {
    creation_id: crypto.randomUUID(),
    title: "Verify greeting",
    description: "Check the greeting implementation.",
    task_type: "task",
  });
  const session = await postJson<Session>(request, "/v1/sessions", {
    project_id: project.id,
    agent_id: agent.id,
  });
  return { workspace, project, projectPath, boardPath, card, agent, session };
}

async function readCard(
  request: APIRequestContext,
  boardPath: string,
  cardId: string,
): Promise<BoardCard> {
  const response = await request.get(`${boardPath}/cards/${cardId}`, {
    headers: AUTH,
  });
  expect(response.ok(), await response.text()).toBeTruthy();
  return (await response.json()) as BoardCard;
}

async function openSession(page: Page, sessionId: string) {
  await page.goto("/#token=e2e-secret");
  await page.waitForURL((url) => !url.hash.startsWith("#token="));
  await page.goto(`/#/sessions/${sessionId}`);
  await expect(
    page.getByRole("textbox", { name: "Message", exact: true }),
  ).toBeEnabled();
}

async function submit(page: Page, command: object) {
  const composer = page.getByRole("textbox", { name: "Message", exact: true });
  await expect(composer).toBeEnabled();
  await composer.fill(`//board-attach ${JSON.stringify(command)}`);
  await composer.press("Enter");
  await expect(composer).toBeEnabled();
}

test.beforeEach(async ({ request }) => {
  await resetSessions(request);
});

test("follows inputs and outputs in both directions and reviews removal", async ({
  page,
  request,
}) => {
  const { boardPath, card, session } = await setup(
    request,
    "Artifact navigation",
  );
  const archived: Artifact["reference"] = {
    change: "2026-12-20-add-greeting",
    archived: true,
    artifact: "tasks",
    section: "2",
  };
  await openSession(page, session.id);
  await submit(page, {
    card_id: card.id,
    artifact: {
      kind: "openspec",
      reference: {
        change: "add-greeting",
        archived: false,
        artifact: "tasks",
        section: "1",
      },
      reason: "Use the implementation checklist.",
    },
  });
  await submit(page, {
    card_id: card.id,
    artifact: {
      kind: "openspec",
      reference: archived,
      reason: "Compare the archived verification.",
    },
  });

  const stored = await readCard(request, boardPath, card.id);
  expect(stored.input_artifacts).toHaveLength(2);

  await page.goto(`/#/sessions/${session.id}/panel/board/cards/${card.id}`);
  const detail = page.locator(".board-card-detail");
  await expect(
    detail.getByRole("heading", { name: "Verify greeting" }),
  ).toBeVisible();
  await detail.getByRole("button", { name: "Artifacts (2)" }).click();
  const currentLink = detail.getByRole("link", {
    name: "add-greeting · Tasks · 1. Implement",
    exact: true,
  });
  await expect(currentLink).toBeVisible();
  await currentLink.click();
  await expect(page).toHaveURL(
    /\/panel\/openspec\/changes\/add-greeting\/tasks\/1$/,
  );
  const panel = page.getByRole("tabpanel", { name: "OpenSpec" });
  await expect(
    panel.getByRole("heading", { name: "1. Implement" }),
  ).toBeInViewport();

  const linked = panel.getByRole("button", { name: "Linked tasks (1)" });
  await linked.click();
  await expect(
    panel.getByRole("link", { name: "Verify greeting" }),
  ).toBeVisible();
  await panel.getByRole("link", { name: "Verify greeting" }).click();
  await expect(
    page.locator(".board-card-detail").getByRole("heading", {
      name: "Verify greeting",
    }),
  ).toBeVisible();

  await page.goto(`/#/sessions/${session.id}`);
  const composer = page.getByRole("textbox", { name: "Message", exact: true });
  await expect(composer).toBeEnabled();
  const target = stored.input_artifacts?.find(
    (item) => item.reference.change === "add-greeting",
  );
  if (!target) throw new Error("Missing stored input artifact");
  await composer.fill(
    `//board-detach ${JSON.stringify({
      card_id: card.id,
      artifact_id: target.id,
      reason: "The checklist is complete.",
    })}`,
  );
  await composer.press("Enter");
  const review = page.getByRole("form", { name: "Artifact removal review" });
  await expect(review).toBeVisible();
  await expect(review).toContainText("Verify greeting");
  await expect(review).toContainText("Use the implementation checklist.");
  await expect(review).toContainText("The checklist is complete.");
  const approve = review.getByRole("button", { name: "Approve removal" });
  const cancel = review.getByRole("button", { name: "Cancel" });
  await expect(approve).toHaveClass(/btn-primary/);
  expect(await cancel.getAttribute("class")).not.toContain("btn-primary");
  await approve.click();
  await expect(
    page.getByRole("region", { name: "Artifact removal review" }),
  ).toContainText("Removed");
  const after = await readCard(request, boardPath, card.id);
  expect(after.input_artifacts?.map((item) => item.id)).toEqual([
    stored.input_artifacts?.find(
      (item) => item.reference.change !== "add-greeting",
    )?.id,
  ]);
});

test("keeps an archived target readable and navigates back to its linked task", async ({
  page,
  request,
}) => {
  const { project, card, session } = await setup(request, "Artifact archive");
  await openSession(page, session.id);
  await submit(page, {
    card_id: card.id,
    artifact: {
      kind: "openspec",
      reference: {
        change: "2026-12-20-add-greeting",
        archived: true,
        artifact: "tasks",
        section: "2",
      },
      reason: "Read the archived verification.",
    },
  });
  await page.goto(`/#/sessions/${session.id}/panel/board/cards/${card.id}`);
  const detail = page.locator(".board-card-detail");
  await detail.getByRole("button", { name: "Artifacts (1)" }).click();
  await detail.getByRole("link", { name: /add-greeting.*Archived/ }).click();
  await expect(page).toHaveURL(
    /\/panel\/openspec\/archive\/2026-12-20-add-greeting\/tasks\/2$/,
  );
  const panel = page.getByRole("tabpanel", { name: "OpenSpec" });
  await expect(
    panel.getByRole("heading", { name: "2. Verify greeting" }),
  ).toBeInViewport();
  await expect(
    panel.getByRole("button", { name: "Linked tasks (1)" }),
  ).toBeVisible();

  await page.goto(
    `/#/projects/${project.id}/openspec/archive/2026-12-20-add-greeting`,
  );
  const projectView = page.getByRole("region", { name: "OpenSpec" });
  await expect(
    projectView.getByRole("button", { name: "Linked tasks (1)" }),
  ).toBeVisible();
  await projectView.getByRole("button", { name: "Linked tasks (1)" }).click();
  await projectView.getByRole("link", { name: "Verify greeting" }).click();
  await expect(
    page.getByRole("article", { name: "Verify greeting" }),
  ).toBeVisible();
});
