import { type APIRequestContext, expect, test } from "@playwright/test";

import { AUTH, resetSessions } from "./helpers";

const MERGE_PATCH = {
  ...AUTH,
  "Content-Type": "application/merge-patch+json",
};

async function postJson(
  request: APIRequestContext,
  path: string,
  data: object,
  expectedStatus = 200,
) {
  const response = await request.post(path, { headers: AUTH, data });
  expect(response.status(), await response.text()).toBe(expectedStatus);
  return response.json();
}

async function getJson(request: APIRequestContext, path: string) {
  const response = await request.get(path, { headers: AUTH });
  expect(response.ok(), await response.text()).toBeTruthy();
  return response.json();
}

async function createSkill(request: APIRequestContext, name: string) {
  return (await postJson(
    request,
    "/v1/skills",
    {
      name,
      description: `Description for ${name}.`,
      body: `Use ${name} carefully.`,
    },
    201,
  )) as { id: string; name: string; skill_ref: string };
}

async function createAgent(
  request: APIRequestContext,
  name: string,
  skillRefs: string[],
) {
  return (await postJson(
    request,
    "/v2/agents",
    {
      name,
      backend_id: "conformance",
      model: null,
      system_prompt: "",
      max_steps: 8,
      skill_refs: skillRefs,
    },
    201,
  )) as { id: string; name: string };
}

async function createBoardProject(
  request: APIRequestContext,
  workspaceId: string,
  name: string,
) {
  const collection = `/v1/workspaces/${workspaceId}/projects`;
  const project = (await postJson(
    request,
    collection,
    { name, directory: null },
    201,
  )) as { id: string; name: string };
  const detail = `${collection}/${project.id}`;
  const enabled = await request.patch(detail, {
    headers: MERGE_PATCH,
    data: { board_enabled: true },
  });
  expect(enabled.ok(), await enabled.text()).toBeTruthy();
  return { ...project, detail, board: `${detail}/board` };
}

async function createCard(
  request: APIRequestContext,
  board: string,
  title: string,
  description: string,
) {
  return (await postJson(
    request,
    `${board}/cards`,
    {
      creation_id: crypto.randomUUID(),
      title,
      description,
      task_type: "task",
    },
    201,
  )) as { id: string };
}

async function waitSessionIdle(request: APIRequestContext, sessionId: string) {
  await expect
    .poll(
      async () =>
        (await getJson(request, `/v1/sessions/${sessionId}`)).active_turn_id,
    )
    .toBeNull();
}

async function finishWorker(
  request: APIRequestContext,
  workspaceId: string,
  projectId: string,
  cardId: string,
  workerId: string,
  summary: string,
) {
  await postJson(
    request,
    `/v2/workspaces/${workspaceId}/projects/${projectId}/board/cards/${cardId}/finish`,
    {
      request_id: crypto.randomUUID(),
      worker_id: workerId,
      summary,
    },
  );
}

test.beforeEach(async ({ request }) => {
  await resetSessions(request);
});

test("requests a Skill from both boards, keeps the opening message and shows it in history", async ({
  page,
  request,
}) => {
  const info = await getJson(request, "/v1/info");
  expect(info.capabilities).toEqual(
    expect.arrayContaining([
      "task-run-skill",
      "task-result-history",
      "project-board-runs",
      "skill-references",
      "session-panel",
    ]),
  );
  const workspaceId = info.active_workspace_id as string;
  const suffix = `${Date.now()}-${Math.random().toString(36).slice(2, 6)}`;
  const project = await createBoardProject(
    request,
    workspaceId,
    `Run Skill ${suffix}`,
  );
  const alphaName = `Alpha Skill ${suffix}`;
  const betaName = `Beta Skill ${suffix}`;
  const alpha = await createSkill(request, alphaName);
  const beta = await createSkill(request, betaName);
  const agent = await createAgent(request, `Run Skill Agent ${suffix}`, [
    alpha.skill_ref,
    beta.skill_ref,
  ]);
  const description = "Keep /compact and @mentions literal.";
  const projectCard = await createCard(
    request,
    project.board,
    `Project launch ${suffix}`,
    description,
  );

  await page.setViewportSize({ width: 1280, height: 900 });
  await page.goto("/#token=e2e-secret");
  await expect(page.getByRole("button", { name: "Sign out" })).toBeVisible();

  // Project board view: choose one Skill and check the literal opening message.
  await page.goto(`/#/projects/${project.id}/board/cards/${projectCard.id}`);
  const projectArticle = page.getByRole("article", {
    name: `Project launch ${suffix}`,
  });
  await projectArticle.getByRole("button", { name: "Run" }).click();
  const projectDialog = page.getByRole("dialog", {
    name: `Run “Project launch ${suffix}”`,
  });
  await projectDialog.getByRole("button", { name: "Add agent" }).click();
  await projectDialog
    .getByRole("combobox", { name: "Agent", exact: true })
    .selectOption(agent.id);
  const alphaChoice = projectDialog.getByRole("radio", {
    name: new RegExp(alphaName.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")),
  });
  await expect(alphaChoice).toBeVisible();
  await alphaChoice.check();
  await expect(
    projectDialog.getByText(`Description for ${alphaName}.`),
  ).toBeVisible();
  const projectLaunch = page.waitForResponse(
    (response) =>
      response.request().method() === "POST" &&
      response.url().endsWith(`/cards/${projectCard.id}/runs`),
  );
  await projectDialog.getByRole("button", { name: "Run", exact: true }).click();
  const projectResponse = await projectLaunch;
  expect(projectResponse.status()).toBe(201);
  expect(projectResponse.request().postDataJSON()).toMatchObject({
    agent_id: agent.id,
    skill_ref: alpha.skill_ref,
  });
  const projectRun = (await projectResponse.json()) as {
    session_id: string;
    worker_id: string;
  };
  await expect(page).toHaveURL(
    new RegExp(`/sessions/${projectRun.session_id}$`),
  );
  await expect(
    page.getByText(`Use the Skill "${alphaName}" for this task.`),
  ).toBeVisible();
  await expect(page.getByText(description)).toBeVisible();
  await waitSessionIdle(request, projectRun.session_id);
  await finishWorker(
    request,
    workspaceId,
    project.id,
    projectCard.id,
    projectRun.worker_id,
    "Project Skill run complete.",
  );

  await page.goto(`/#/projects/${project.id}/board/cards/${projectCard.id}`);
  const finishedProjectArticle = page.getByRole("article", {
    name: `Project launch ${suffix}`,
  });
  await finishedProjectArticle
    .getByRole("button", { name: "Results (1)" })
    .click();
  const projectResults = finishedProjectArticle.getByRole("region", {
    name: "Results",
  });
  await expect(
    projectResults.getByText("Project Skill run complete."),
  ).toBeVisible();
  const projectResultRequested = projectResults
    .locator(".board-result-skill details.board-requested-skill")
    .first();
  await expect(projectResultRequested.locator("summary")).toContainText(
    `Requested Skill: ${alphaName}`,
  );
  await projectResultRequested.locator("summary").click();
  await expect(projectResultRequested.getByText(alpha.skill_ref)).toBeVisible();
  await finishedProjectArticle
    .getByRole("button", {
      name: `More actions Project launch ${suffix}`,
    })
    .click();
  await page.getByRole("menuitem", { name: "Previous runs" }).click();
  const projectHistory = finishedProjectArticle.getByRole("region", {
    name: "Previous runs",
  });
  const projectHistoryItem = projectHistory
    .getByRole("listitem")
    .filter({ hasText: "Requested Skill" })
    .first();
  await expect(projectHistoryItem).toContainText(
    `Requested Skill: ${alphaName}`,
  );
  await projectHistoryItem
    .locator("details.board-requested-skill summary")
    .click();
  await expect(projectHistoryItem.getByText(alpha.skill_ref)).toBeVisible();

  // Session board view: use the chat's prefilled membership and request another Skill.
  const source = (await postJson(
    request,
    "/v1/sessions",
    { project_id: project.id, agent_id: agent.id },
    201,
  )) as { id: string };
  const sessionCard = await createCard(
    request,
    project.board,
    `Session launch ${suffix}`,
    description,
  );
  await page.goto(
    `/#/sessions/${source.id}/panel/board/projects/${project.id}/cards/${sessionCard.id}`,
  );
  const panel = page.getByRole("tabpanel");
  await expect(
    panel.getByRole("heading", { name: `Session launch ${suffix}` }),
  ).toBeVisible();
  await panel.getByRole("button", { name: "Run", exact: true }).click();
  const sessionDialog = page.getByRole("dialog", {
    name: `Run “Session launch ${suffix}”`,
  });
  await expect(
    sessionDialog.getByRole("combobox", { name: "Agent", exact: true }),
  ).toHaveValue(agent.id);
  const betaChoice = sessionDialog.getByRole("radio", {
    name: new RegExp(betaName.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")),
  });
  await expect(betaChoice).toBeVisible();
  await betaChoice.focus();
  await expect(betaChoice).toBeFocused();
  await page.keyboard.press("Space");
  await expect(betaChoice).toBeChecked();
  const sessionLaunch = page.waitForResponse(
    (response) =>
      response.request().method() === "POST" &&
      response.url().endsWith(`/cards/${sessionCard.id}/runs`),
  );
  await sessionDialog.getByRole("button", { name: "Run", exact: true }).click();
  const sessionResponse = await sessionLaunch;
  expect(sessionResponse.status()).toBe(201);
  expect(sessionResponse.request().postDataJSON()).toMatchObject({
    agent_id: agent.id,
    skill_ref: beta.skill_ref,
  });
  const sessionRun = (await sessionResponse.json()) as {
    session_id: string;
    worker_id: string;
  };
  await expect(page).toHaveURL(
    new RegExp(`/sessions/${sessionRun.session_id}$`),
  );
  await expect(
    page.getByText(`Use the Skill "${betaName}" for this task.`),
  ).toBeVisible();
  await waitSessionIdle(request, sessionRun.session_id);
  await finishWorker(
    request,
    workspaceId,
    project.id,
    sessionCard.id,
    sessionRun.worker_id,
    "Session Skill run complete.",
  );

  await page.goto(
    `/#/sessions/${source.id}/panel/board/projects/${project.id}/cards/${sessionCard.id}`,
  );
  const sessionPanel = page.getByRole("tabpanel");
  await sessionPanel.getByRole("button", { name: "Results (1)" }).click();
  const sessionResults = sessionPanel.getByRole("region", {
    name: "Results",
  });
  await expect(
    sessionResults.getByText("Session Skill run complete."),
  ).toBeVisible();
  const sessionResultRequested = sessionResults
    .locator(".board-result-skill details.board-requested-skill")
    .first();
  await expect(sessionResultRequested.locator("summary")).toContainText(
    `Requested Skill: ${betaName}`,
  );
  await sessionResultRequested.locator("summary").click();
  await expect(sessionResultRequested.getByText(beta.skill_ref)).toBeVisible();
  const sessionHistory = sessionPanel.getByRole("region", {
    name: "Previous runs",
  });
  const sessionHistoryItem = sessionHistory
    .getByRole("listitem")
    .filter({ hasText: "Requested Skill" })
    .first();
  await expect(sessionHistoryItem).toContainText(
    `Requested Skill: ${betaName}`,
  );
  await sessionHistoryItem
    .locator("details.board-requested-skill summary")
    .click();
  await expect(sessionHistoryItem.getByText(beta.skill_ref)).toBeVisible();
});
