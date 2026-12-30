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

interface BoardCard {
  id: string;
  title: string;
  column_id: string;
  relations?: { id: string; direction: string; peer: { id: string } }[];
  blockers?: { id: string }[];
}

interface Worker {
  id: string;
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
  expect(info.capabilities).toContain("task-relations");
  const workspace = info.active_workspace_id;
  const collection = `/v1/workspaces/${workspace}/projects`;
  const suffix = `${Date.now()}-${Math.random().toString(36).slice(2, 7)}`;
  const project = await postJson<Project>(request, collection, {
    name: `${label} ${suffix}`,
  });
  const projectPath = `${collection}/${project.id}`;
  const enabled = await request.patch(projectPath, {
    headers: { ...AUTH, "Content-Type": "application/merge-patch+json" },
    data: { board_enabled: true },
  });
  expect(enabled.ok(), await enabled.text()).toBeTruthy();
  const agent = await seedAgent(request, `${label} writer ${suffix}`);
  return {
    workspace,
    project,
    projectPath,
    boardPath: `${projectPath}/board`,
    agent,
  };
}

async function createCard(
  request: APIRequestContext,
  boardPath: string,
  title: string,
): Promise<BoardCard> {
  return postJson<BoardCard>(request, `${boardPath}/cards`, {
    creation_id: crypto.randomUUID(),
    title,
    description: "Start a check.",
    task_type: "task",
  });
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

async function createSession(
  request: APIRequestContext,
  projectId: string,
  agentId: string,
): Promise<Session> {
  return postJson<Session>(request, "/v1/sessions", {
    project_id: projectId,
    agent_id: agentId,
  });
}

async function openSession(page: Page, sessionId: string) {
  await page.goto("/#token=e2e-secret");
  await page.waitForURL((url) => !url.hash.startsWith("#token="));
  await page.goto(`/#/sessions/${sessionId}`);
  await expect(
    page.getByRole("textbox", { name: "Message", exact: true }),
  ).toBeEnabled();
}

test.beforeEach(async ({ request }) => {
  await resetSessions(request);
});

test("approves an inline relation review, blocks a start, and navigates back", async ({
  page,
  request,
}) => {
  const { workspace, project, boardPath, agent } = await setup(
    request,
    "Relation approval",
  );
  const subject = await createCard(request, boardPath, "Dependent work");
  const prerequisite = await createCard(
    request,
    boardPath,
    "Prerequisite work",
  );
  const session = await createSession(request, project.id, agent.id);
  await openSession(page, session.id);

  const composer = page.getByRole("textbox", { name: "Message", exact: true });
  await composer.fill(
    `//board-link ${JSON.stringify({
      card_id: subject.id,
      relation: {
        kind: "depends_on",
        target_card_id: prerequisite.id,
        reason: "Needed for the plan.",
      },
    })}`,
  );
  await composer.press("Enter");
  const review = page.getByRole("form", { name: "Dependency review" });
  await expect(review).toBeVisible();
  await expect(review).toContainText(
    `Relation change requested by ${agent.name}`,
  );
  await expect(review).toContainText(project.name);
  await expect(review).toContainText("Dependent work");
  await expect(review).toContainText("Prerequisite work");
  await expect(review).toContainText("Needed for the plan.");
  await expect(review).toContainText("Adds a prerequisite");
  await expect(review.getByRole("button", { name: /Allow/ })).toHaveCount(0);

  const approve = review.getByRole("button", { name: "Approve link" });
  const cancel = review.getByRole("button", { name: "Cancel" });
  await expect(approve).toHaveClass(/btn-primary/);
  expect(await cancel.getAttribute("class")).not.toContain("btn-primary");
  const approveBox = await approve.boundingBox();
  const cancelBox = await cancel.boundingBox();
  if (!approveBox || !cancelBox)
    throw new Error("Missing relation review action geometry");
  expect(approveBox.x + approveBox.width).toBeLessThanOrEqual(cancelBox.x);
  await approve.click();

  const history = page.getByRole("region", { name: "Dependency review" });
  await expect(history).toContainText("Applied");
  await expect(history.getByRole("button")).toHaveCount(0);
  await expect(
    page.getByRole("form", { name: "Dependency review" }),
  ).toHaveCount(0);
  await page.reload();
  await expect(
    page.getByRole("form", { name: "Dependency review" }),
  ).toHaveCount(0);

  const linked = await readCard(request, boardPath, subject.id);
  expect(linked.relations?.[0]?.direction).toBe("depends_on");
  expect([...(linked.blockers ?? []).map((item) => item.id)]).toEqual([
    prerequisite.id,
  ]);

  const cardUrl = (id: string) => `#/projects/${project.id}/board/cards/${id}`;
  const blocked = await request.post(
    `/v2/workspaces/${workspace}/projects/${project.id}/board/cards/${subject.id}/take`,
    { headers: AUTH, data: { request_id: crypto.randomUUID() } },
  );
  expect(blocked.status()).toBe(409);
  expect((await blocked.json()).code).toBe("board_dependency_blocked");

  const taken = await postJson<{ worker: Worker }>(
    request,
    `/v2/workspaces/${workspace}/projects/${project.id}/board/cards/${prerequisite.id}/take`,
    { request_id: crypto.randomUUID() },
  );
  await postJson(
    request,
    `/v2/workspaces/${workspace}/projects/${project.id}/board/cards/${prerequisite.id}/finish`,
    {
      request_id: crypto.randomUUID(),
      worker_id: taken.worker.id,
      summary: "Prerequisite complete.",
    },
  );
  const started = await postJson<{ worker: Worker }>(
    request,
    `/v2/workspaces/${workspace}/projects/${project.id}/board/cards/${subject.id}/take`,
    { request_id: crypto.randomUUID() },
  );
  expect(started.worker.id).toBeTruthy();

  await page.goto(cardUrl(subject.id));
  const subjectCard = page.getByRole("article", { name: "Dependent work" });
  await expect(subjectCard).toBeVisible();
  await subjectCard.getByRole("button", { name: /Links/ }).click();
  await subjectCard.getByRole("link", { name: "Prerequisite work" }).click();
  await expect(
    page.getByRole("article", { name: "Prerequisite work" }),
  ).toBeVisible();
  await page.goBack();
  await expect(
    page.getByRole("article", { name: "Dependent work" }),
  ).toBeVisible();
});

test("denies a relation review without changing the graph", async ({
  page,
  request,
}) => {
  const { project, boardPath, agent } = await setup(request, "Relation denial");
  const subject = await createCard(request, boardPath, "Subject work");
  const peer = await createCard(request, boardPath, "Peer work");
  const session = await createSession(request, project.id, agent.id);
  await openSession(page, session.id);
  const composer = page.getByRole("textbox", { name: "Message", exact: true });
  await composer.fill(
    `//board-link ${JSON.stringify({
      card_id: subject.id,
      relation: {
        kind: "depends_on",
        target_card_id: peer.id,
        reason: "Discuss first.",
      },
    })}`,
  );
  await composer.press("Enter");
  const review = page.getByRole("form", { name: "Dependency review" });
  await review.getByRole("button", { name: "Cancel" }).click();
  const history = page.getByRole("region", { name: "Dependency review" });
  await expect(history).toContainText("Rejected");
  const card = await readCard(request, boardPath, subject.id);
  expect(card.relations ?? []).toEqual([]);
});
