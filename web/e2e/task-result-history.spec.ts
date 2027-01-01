import { type APIRequestContext, expect, test } from "@playwright/test";
import { AUTH, seedAgent } from "./helpers";

const MERGE_PATCH = {
  ...AUTH,
  "Content-Type": "application/merge-patch+json",
};

async function getJson(request: APIRequestContext, path: string) {
  const response = await request.get(path, { headers: AUTH });
  expect(response.ok(), await response.text()).toBeTruthy();
  return response.json();
}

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
  boardPath: string,
  title: string,
  description: string | null = null,
) {
  return (await postJson(
    request,
    `${boardPath}/cards`,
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

async function sendTurn(
  request: APIRequestContext,
  sessionId: string,
  text: string,
) {
  const response = await request.post(`/v1/sessions/${sessionId}/turns`, {
    headers: AUTH,
    data: { text },
  });
  expect(response.status(), await response.text()).toBe(202);
  await waitSessionIdle(request, sessionId);
}

test("finishes manually, reopens completed work and retains results after reload", async ({
  page,
  request,
}) => {
  const info = await getJson(request, "/v1/info");
  const workspaceId = info.active_workspace_id as string;
  expect(info.capabilities).toContain("task-result-history");
  const project = await createBoardProject(
    request,
    workspaceId,
    `Manual finish ${Date.now()}`,
  );
  const title = `Release checklist ${Date.now()}`;
  const card = await createCard(
    request,
    project.board,
    title,
    "Check the release notes.",
  );
  const summary = `Manual result ${Date.now()}`;

  await page.goto("/#token=e2e-secret");
  await page.goto(`/#/projects/${project.id}/board/cards/${card.id}`);
  let article = page.getByRole("article", { name: title });
  await expect(article).toBeVisible();
  const take = page.waitForResponse(
    (response) =>
      response.request().method() === "POST" &&
      response.url().endsWith(`/cards/${card.id}/take`) &&
      response.ok(),
  );
  await article.getByRole("button", { name: "Take", exact: true }).click();
  expect((await take).url()).toContain("/v2/");
  await expect(article).toContainText("1 active worker");
  await expect(
    article.getByRole("button", { name: "Finish", exact: true }),
  ).toBeVisible();

  await article.getByRole("button", { name: "Finish", exact: true }).click();
  const dialog = page.getByRole("dialog", { name: `Finish “${title}”` });
  const confirm = dialog.getByRole("button", { name: "Finish", exact: true });
  await expect(confirm).toBeDisabled();
  await expect(dialog.getByRole("radio")).toBeChecked();
  await dialog.getByLabel("Result").fill("   ");
  await expect(confirm).toBeDisabled();
  await dialog.getByLabel("Result").fill(summary);
  const finish = page.waitForResponse(
    (response) =>
      response.request().method() === "POST" &&
      response.url().endsWith(`/cards/${card.id}/finish`) &&
      response.ok(),
  );
  await confirm.click();
  expect((await finish).url()).toContain("/v2/");
  await expect(dialog).toHaveCount(0);

  const done = page.getByRole("region", { name: "Done" });
  article = done.getByRole("article", { name: title });
  await expect(article).toBeVisible();
  await expect(article.getByText(/active worker/)).toHaveCount(0);
  await article.getByRole("button", { name: "Results (1)" }).click();
  await expect(article.getByText("Completed", { exact: true })).toBeVisible();
  await expect(article.getByText(summary)).toBeVisible();

  await page.reload();
  article = page
    .getByRole("region", { name: "Done" })
    .getByRole("article", { name: title });
  await expect(article).toBeVisible();
  await article.getByRole("button", { name: "Results (1)" }).click();
  await expect(article.getByText(summary)).toBeVisible();

  const reopen = page.waitForResponse(
    (response) =>
      response.request().method() === "POST" &&
      response.url().endsWith(`/cards/${card.id}/take`) &&
      response.ok(),
  );
  await article.getByRole("button", { name: "Take", exact: true }).click();
  await reopen;
  article = page
    .getByRole("region", { name: "In progress" })
    .getByRole("article", { name: title });
  await expect(article).toBeVisible();
  await expect(article).toContainText("1 active worker");
  await expect(
    article.getByRole("button", { name: "Results (1)" }),
  ).toBeVisible();
});

test("records a failed Take into chat, shows stalled work and recovers by new work", async ({
  page,
  request,
}) => {
  const info = await getJson(request, "/v1/info");
  const workspaceId = info.active_workspace_id as string;
  const project = await createBoardProject(
    request,
    workspaceId,
    `Stalled recovery ${Date.now()}`,
  );
  const card = await createCard(request, project.board, "/fail");
  const session = (await postJson(
    request,
    "/v1/sessions",
    { project_id: project.id, backend_id: "conformance" },
    201,
  )) as { id: string };

  await page.goto("/#token=e2e-secret");
  await page.goto(
    `/#/sessions/${session.id}/panel/board/projects/${project.id}/cards/${card.id}`,
  );
  const panel = page.getByRole("tabpanel");
  await expect(
    panel.getByRole("heading", { name: "/fail", exact: true }),
  ).toBeVisible();
  const takeIntoChat = page.waitForResponse(
    (response) =>
      response.request().method() === "POST" &&
      response.url().endsWith(`/cards/${card.id}/take-into-chat`),
  );
  await panel.getByRole("button", { name: "Take into chat" }).click();
  const admission = await takeIntoChat;
  expect(admission.status()).toBe(202);
  expect(admission.url()).toContain("/v2/");
  await waitSessionIdle(request, session.id);
  await expect
    .poll(async () => {
      const current = await getJson(
        request,
        `${project.board}/cards/${card.id}/results`,
      );
      return current.items.map((item: { outcome: string }) => item.outcome);
    })
    .toEqual(["failed"]);
  await expect
    .poll(
      async () =>
        (await getJson(request, `${project.board}/cards/${card.id}`))
          .active_workers.length,
    )
    .toBe(0);
  await page.evaluate(() => window.dispatchEvent(new Event("focus")));
  await expect(panel.getByText("No active workers")).toBeVisible();
  await panel.getByRole("button", { name: "Results (1)" }).click();
  await expect(panel.getByText("Failed", { exact: true })).toBeVisible();

  const recover = page.waitForResponse(
    (response) =>
      response.request().method() === "POST" &&
      response.url().endsWith(`/cards/${card.id}/take`) &&
      response.ok(),
  );
  await panel.getByRole("button", { name: "Take", exact: true }).click();
  await recover;
  await expect(panel.getByText("No active workers")).toHaveCount(0);
  await expect(
    panel.getByRole("button", { name: /1 active worker/ }),
  ).toBeVisible();
  await expect(panel.getByText("Failed", { exact: true })).toBeVisible();
});

test("counts a group launch once and finishes it explicitly through an agent tool", async ({
  page,
  request,
}) => {
  const info = await getJson(request, "/v1/info");
  const workspaceId = info.active_workspace_id as string;
  const project = await createBoardProject(
    request,
    workspaceId,
    `Group history ${Date.now()}`,
  );
  const firstAgent = await seedAgent(request, `Group first ${Date.now()}`);
  const secondAgent = await seedAgent(request, `Group second ${Date.now()}`);
  const title = `Group launch ${Date.now()}`;
  const card = await createCard(
    request,
    project.board,
    title,
    "Reply with the current task status.",
  );

  await page.goto("/#token=e2e-secret");
  await page.goto(`/#/projects/${project.id}/board/cards/${card.id}`);
  const article = page.getByRole("article", { name: title });
  await article.getByRole("button", { name: "Run", exact: true }).click();
  const dialog = page.getByRole("dialog", { name: `Run “${title}”` });
  const add = dialog.getByRole("button", { name: "Add agent" });
  await expect(add).toBeEnabled();
  await add.click();
  await add.click();
  await dialog
    .getByRole("combobox", { name: "Agent", exact: true })
    .nth(0)
    .selectOption(firstAgent.id);
  await dialog
    .getByRole("combobox", { name: "Agent", exact: true })
    .nth(1)
    .selectOption(secondAgent.id);
  await dialog.getByLabel("Name").nth(0).fill("First");
  await dialog.getByLabel("Name").nth(1).fill("Second");
  const launch = page.waitForResponse(
    (response) =>
      response.request().method() === "POST" &&
      response.url().endsWith(`/cards/${card.id}/runs`),
  );
  await dialog.getByRole("button", { name: "Run", exact: true }).click();
  const launched = await launch;
  expect(launched.status()).toBe(201);
  expect(launched.url()).toContain("/v2/");
  const run = (await launched.json()) as {
    session_id: string;
    worker_id: string;
  };
  expect(launched.request().postDataJSON()).toMatchObject({
    agent_participants: [
      { agent_id: firstAgent.id, display_name: "First" },
      { agent_id: secondAgent.id, display_name: "Second" },
    ],
  });
  await expect(page).toHaveURL(new RegExp(`/sessions/${run.session_id}$`));
  await waitSessionIdle(request, run.session_id);
  const launchedCard = await getJson(
    request,
    `${project.board}/cards/${card.id}`,
  );
  expect(launchedCard.active_workers).toHaveLength(1);
  expect(launchedCard.active_workers[0].id).toBe(run.worker_id);
  expect(
    launchedCard.active_workers[0].roster.map(
      (member: { name: string }) => member.name,
    ),
  ).toEqual(["First", "Second"]);

  const summary = `Agent finished group work ${Date.now()}`;
  const finisher = (await postJson(
    request,
    "/v1/sessions",
    { project_id: project.id, agent_id: firstAgent.id },
    201,
  )) as { id: string };
  await sendTurn(
    request,
    finisher.id,
    `/board-finish ${JSON.stringify({
      card_id: card.id,
      worker_id: run.worker_id,
      summary,
    })}`,
  );
  await expect
    .poll(async () => {
      const current = await getJson(
        request,
        `${project.board}/cards/${card.id}`,
      );
      return {
        workers: current.active_workers.length,
        results: current.result_count,
      };
    })
    .toEqual({ workers: 0, results: 1 });
  const history = await getJson(
    request,
    `${project.board}/cards/${card.id}/results`,
  );
  expect(history.items).toHaveLength(1);
  expect(history.items[0]).toMatchObject({
    outcome: "completed",
    summary,
    author: { kind: "agent", id: firstAgent.id },
  });

  await page.goto(`/#/projects/${project.id}/board/cards/${card.id}`);
  const doneCard = page
    .getByRole("region", { name: "Done" })
    .getByRole("article", { name: title });
  await expect(doneCard).toBeVisible();
  await doneCard.getByRole("button", { name: "Results (1)" }).click();
  await expect(doneCard.getByText(summary)).toBeVisible();
  await expect(doneCard.getByText("Completed", { exact: true })).toBeVisible();

  await page.goto(
    `/#/sessions/${finisher.id}/panel/board/projects/${project.id}/cards/${card.id}`,
  );
  const panel = page.getByRole("tabpanel");
  await expect(panel.getByRole("heading", { name: title })).toBeVisible();
  await expect(panel.getByText("Done", { exact: true })).toBeVisible();
  await panel.getByRole("button", { name: "Results (1)" }).click();
  await expect(panel.getByText(summary)).toBeVisible();

  await postJson(
    request,
    `/v2/workspaces/${workspaceId}/projects/${project.id}/board/cards/${card.id}/take`,
    { request_id: crypto.randomUUID() },
  );
  await page.evaluate(() => window.dispatchEvent(new Event("focus")));
  await expect(panel.getByText("In progress", { exact: true })).toBeVisible();
  await expect(
    panel.getByRole("button", { name: /1 active worker/ }),
  ).toBeVisible();
  await expect(panel.getByText(summary)).toBeVisible();

  await page.goto(`/#/projects/${project.id}/board/cards/${card.id}`);
  const reopened = page
    .getByRole("region", { name: "In progress" })
    .getByRole("article", { name: title });
  await expect(reopened).toBeVisible();
  await expect(reopened).toContainText("1 active worker");
  await expect(
    reopened.getByRole("button", { name: "Results (1)" }),
  ).toBeVisible();
});
