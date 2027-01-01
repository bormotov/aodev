import {
  type APIRequestContext,
  expect,
  type Locator,
  test,
} from "@playwright/test";
import { AUTH, resetSessions, seedAgent } from "./helpers";

const MERGE_PATCH = {
  ...AUTH,
  "Content-Type": "application/merge-patch+json",
};

async function getJson(request: APIRequestContext, path: string) {
  const response = await request.get(path, { headers: AUTH });
  expect(response.ok(), await response.text()).toBeTruthy();
  return response.json();
}

async function createBoardProject(
  request: APIRequestContext,
  workspaceId: string,
  name: string,
) {
  const collection = `/v1/workspaces/${workspaceId}/projects`;
  const created = await request.post(collection, {
    headers: AUTH,
    data: { name, directory: null },
  });
  expect(created.ok(), await created.text()).toBeTruthy();
  const project = (await created.json()) as { id: string; name: string };
  const detail = `${collection}/${project.id}`;
  const enabled = await request.patch(detail, {
    headers: MERGE_PATCH,
    data: { board_enabled: true },
  });
  expect(enabled.ok(), await enabled.text()).toBeTruthy();
  return { ...project, detail, board: `${detail}/board` };
}

async function createSession(
  request: APIRequestContext,
  projectId: string,
  agentId: string,
  title?: string,
) {
  const created = await request.post("/v1/sessions", {
    headers: AUTH,
    data: { project_id: projectId, agent_id: agentId },
  });
  expect(created.ok(), await created.text()).toBeTruthy();
  const session = (await created.json()) as { id: string };
  if (title) {
    const renamed = await request.patch(`/v1/sessions/${session.id}`, {
      headers: MERGE_PATCH,
      data: { title },
    });
    expect(renamed.ok(), await renamed.text()).toBeTruthy();
  }
  return session.id;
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

async function waitForCard(
  request: APIRequestContext,
  boardPath: string,
  title: string,
) {
  let cardId = "";
  await expect
    .poll(async () => {
      const board = await getJson(request, boardPath);
      const card = (board.cards as { id: string; title: string }[]).find(
        (item) => item.title === title,
      );
      cardId = card?.id ?? "";
      return cardId;
    })
    .not.toBe("");
  return cardId;
}

test("links creation, agent take, Run and Take into chat through moves and fresh browser links", async ({
  page,
  request,
}) => {
  await resetSessions(request);
  const info = await (await request.get("/v1/info", { headers: AUTH })).json();
  expect(info.capabilities).toEqual(
    expect.arrayContaining([
      "projects",
      "project-kanban-board",
      "project-board-runs",
      "project-board-session-summaries",
      "task-session-links",
      "session-project-move",
      "session-panel",
    ]),
  );
  const workspaceId = info.active_workspace_id as string;
  const nonce = Date.now();
  const projectA = await createBoardProject(
    request,
    workspaceId,
    `Task links A ${nonce}`,
  );
  const projectB = await createBoardProject(
    request,
    workspaceId,
    `Task links B ${nonce}`,
  );
  const writer = await seedAgent(request, `Task writer ${nonce}`);
  const taker = await seedAgent(request, `Task taker ${nonce}`);
  const historicalTaker = (article: Locator) =>
    info.capabilities.includes("task-result-history")
      ? article.getByText(`First taken by agent (${taker.name})`)
      : article.getByRole("img", { name: `Taken by agent (${taker.name})` });
  const sessionS = await createSession(request, projectA.id, writer.id);
  const takingTitle = `Taking chat ${nonce}`;
  const sessionT = await createSession(
    request,
    projectA.id,
    taker.id,
    takingTitle,
  );
  let launchedSessionId = "";
  try {
    const cardTitle = `Prepare release ${nonce}`;
    const cardDescription = "Check the release checklist";
    await sendTurn(
      request,
      sessionS,
      `/board-add ${JSON.stringify({
        creation_id: `creation-${nonce}`,
        title: cardTitle,
        description: cardDescription,
      })}`,
    );
    const cardId = await waitForCard(request, projectA.board, cardTitle);
    expect((await getJson(request, `/v1/sessions/${sessionS}`)).title).toBe(
      cardTitle,
    );

    await sendTurn(
      request,
      sessionT,
      `/board-take ${JSON.stringify({ card_id: cardId })}`,
    );
    const takenCard = await getJson(
      request,
      `${projectA.board}/cards/${cardId}`,
    );
    expect(takenCard.taker).toEqual({ kind: "agent", id: taker.id });
    expect((await getJson(request, `/v1/sessions/${sessionT}`)).title).toBe(
      takingTitle,
    );

    await page.goto("/#token=e2e-secret");
    await page.goto(`/#/sessions/${sessionS}`);
    await expect(page.getByRole("heading", { name: cardTitle })).toBeVisible();
    const composer = page.getByRole("textbox", {
      name: "Message",
      exact: true,
    });
    await expect(composer).toBeEnabled();
    await composer.fill("Keep this draft through take into chat");
    const toolbar = page.getByRole("toolbar", { name: "Tasks" });
    const taskLink = toolbar.getByRole("link", { name: new RegExp(cardTitle) });
    await expect(taskLink).toHaveAttribute(
      "href",
      `#/sessions/${sessionS}/panel/board/projects/${projectA.id}/cards/${cardId}`,
    );
    await taskLink.click();
    await expect(page).toHaveURL(
      new RegExp(
        `/sessions/${sessionS}/panel/board/projects/${projectA.id}/cards/${cardId}$`,
      ),
    );
    await expect(composer).toHaveValue(
      "Keep this draft through take into chat",
    );
    const panel = page.getByRole("tabpanel");
    await expect(panel.getByRole("heading", { name: cardTitle })).toBeVisible();
    const takenIntoChat = page.waitForResponse(
      (response) =>
        response.request().method() === "POST" &&
        response.url().endsWith(`/cards/${cardId}/take-into-chat`) &&
        response.status() === 202,
    );
    await panel.getByRole("button", { name: "Take into chat" }).click();
    expect((await takenIntoChat).ok()).toBeTruthy();
    await waitSessionIdle(request, sessionS);
    await expect(composer).toHaveValue(
      "Keep this draft through take into chat",
    );
    await expect(composer).toBeEnabled();
    const literal = `${cardTitle}\n\n${cardDescription}`;
    const messages = await getJson(
      request,
      `/v1/sessions/${sessionS}/messages`,
    );
    expect(
      (
        messages.items as {
          role: string;
          content: { type: string; text?: string }[];
        }[]
      ).filter(
        (message) =>
          message.role === "user" &&
          message.content.some(
            (part) => part.type === "text" && part.text === literal,
          ),
      ),
    ).toHaveLength(1);

    await panel.getByRole("link", { name: "Open full board" }).click();
    await expect(page).toHaveURL(
      new RegExp(`/projects/${projectA.id}/board/cards/${cardId}$`),
    );
    const cardArticle = page.getByRole("article", { name: cardTitle });
    await expect(cardArticle).toBeFocused();
    await expect(historicalTaker(cardArticle)).toBeVisible();
    await cardArticle.getByRole("button", { name: "Run", exact: true }).click();
    const runDialog = page.getByRole("dialog", {
      name: `Run “${cardTitle}”`,
    });
    await runDialog.getByRole("button", { name: "Add agent" }).click();
    await runDialog
      .getByRole("combobox", { name: "Agent", exact: true })
      .selectOption(writer.id);
    const runResponse = page.waitForResponse(
      (response) =>
        response.request().method() === "POST" &&
        response.url().endsWith(`/cards/${cardId}/runs`) &&
        response.ok(),
    );
    await runDialog.getByRole("button", { name: "Run", exact: true }).click();
    launchedSessionId = (
      (await (await runResponse).json()) as {
        session_id: string;
      }
    ).session_id;
    await expect(page).toHaveURL(new RegExp(`/sessions/${launchedSessionId}$`));
    await waitSessionIdle(request, launchedSessionId);
    const launched = await getJson(
      request,
      `/v1/sessions/${launchedSessionId}`,
    );
    expect(launched.title).toBe(cardTitle);
    expect(launched.agent_id).toBe(writer.id);
    await expect(page.locator(".page-header .agent-chip")).toHaveText(
      writer.name,
    );

    await page.goBack();
    await expect(page).toHaveURL(
      new RegExp(`/projects/${projectA.id}/board/cards/${cardId}$`),
    );
    await expect(cardArticle).toBeFocused();
    await cardArticle
      .getByRole("button", { name: `More actions ${cardTitle}` })
      .click();
    await page.getByRole("menuitem", { name: "Linked sessions" }).click();
    const linked = cardArticle.getByRole("region", {
      name: "Linked sessions",
    });
    await expect(linked.getByRole("listitem")).toHaveCount(3);
    const linkedItem = (sessionId: string) =>
      linked.locator(`li:has(a[href="#/sessions/${sessionId}"])`);
    await expect(linkedItem(sessionS)).toContainText("Created here");
    await expect(linkedItem(sessionS)).toContainText("Taken into chat");
    await expect(linkedItem(sessionT)).toContainText("Taken by agent");
    await expect(linkedItem(launchedSessionId)).toContainText("Run");
    await linkedItem(sessionS).getByRole("link").click();
    await expect(page).toHaveURL(new RegExp(`/sessions/${sessionS}$`));

    const moveTo = async (destination: string) => {
      const row = page.locator(
        `li.session-tree-node:has(a[href="#/sessions/${sessionS}"])`,
      );
      await row.locator(".session-row").hover();
      await row.locator(".session-overflow button").click();
      await page.getByRole("menuitem", { name: "Move to" }).click();
      await page
        .getByRole("menuitem", { name: destination, exact: true })
        .click();
    };
    await moveTo(projectB.name);
    await expect
      .poll(
        async () =>
          (await getJson(request, `/v1/sessions/${sessionS}`)).project_id,
      )
      .toBe(projectB.id);
    await expect(
      page.locator(".page-header").getByRole("link", {
        name: projectB.name,
        exact: true,
      }),
    ).toBeVisible();

    const cardBTitle = `B follow-up ${nonce}`;
    const cardBDescription = "Second card details";
    await sendTurn(
      request,
      sessionS,
      `/board-add ${JSON.stringify({
        creation_id: `creation-b-${nonce}`,
        title: cardBTitle,
        description: cardBDescription,
      })}`,
    );
    const cardBId = await waitForCard(request, projectB.board, cardBTitle);
    expect((await getJson(request, `/v1/sessions/${sessionS}`)).title).toBe(
      cardTitle,
    );
    await page.reload();
    await expect(
      page.locator(".page-header").getByRole("link", {
        name: projectB.name,
        exact: true,
      }),
    ).toBeVisible();
    const movedToolbar = page.getByRole("toolbar", { name: "Tasks" });
    const aLink = movedToolbar.getByRole("link", {
      name: new RegExp(cardTitle),
    });
    const bLink = movedToolbar.getByRole("link", {
      name: new RegExp(cardBTitle),
    });
    await expect(aLink).toHaveAttribute(
      "href",
      `#/projects/${projectA.id}/board/cards/${cardId}`,
    );
    await expect(bLink).toHaveAttribute(
      "href",
      `#/sessions/${sessionS}/panel/board/projects/${projectB.id}/cards/${cardBId}`,
    );
    await aLink.click();
    await expect(page).toHaveURL(
      new RegExp(`/projects/${projectA.id}/board/cards/${cardId}$`),
    );
    await expect(page.getByRole("article", { name: cardTitle })).toBeFocused();
    await page.goBack();
    await expect(page).toHaveURL(new RegExp(`/sessions/${sessionS}$`));

    const movedComposer = page.getByRole("textbox", {
      name: "Message",
      exact: true,
    });
    await movedComposer.fill("Keep this B draft");
    await page
      .getByRole("toolbar", { name: "Tasks" })
      .getByRole("link", { name: new RegExp(cardBTitle) })
      .click();
    await expect(page).toHaveURL(
      new RegExp(
        `/sessions/${sessionS}/panel/board/projects/${projectB.id}/cards/${cardBId}$`,
      ),
    );
    await expect(movedComposer).toHaveValue("Keep this B draft");
    const movedPanel = page.getByRole("tabpanel");
    await expect(
      movedPanel.getByRole("heading", { name: cardBTitle }),
    ).toBeVisible();
    await movedPanel.getByRole("button", { name: "Linked sessions" }).click();
    await movedPanel
      .getByRole("region", { name: "Linked sessions" })
      .getByRole("link", { name: new RegExp(cardTitle) })
      .click();
    await expect(page).toHaveURL(new RegExp(`/sessions/${sessionS}$`));
    await expect(
      page.getByRole("textbox", { name: "Message", exact: true }),
    ).toHaveValue("Keep this B draft");

    await moveTo("No project");
    await expect
      .poll(
        async () =>
          (await getJson(request, `/v1/sessions/${sessionS}`)).project_id,
      )
      .toBeNull();
    const detachedToolbar = page.getByRole("toolbar", { name: "Tasks" });
    const detachedA = detachedToolbar.getByRole("link", {
      name: new RegExp(cardTitle),
    });
    const detachedB = detachedToolbar.getByRole("link", {
      name: new RegExp(cardBTitle),
    });
    await expect(detachedA).toHaveAttribute(
      "href",
      `#/projects/${projectA.id}/board/cards/${cardId}`,
    );
    await expect(detachedB).toHaveAttribute(
      "href",
      `#/projects/${projectB.id}/board/cards/${cardBId}`,
    );
    await detachedA.click();
    await expect(page).toHaveURL(
      new RegExp(`/projects/${projectA.id}/board/cards/${cardId}$`),
    );
    await expect(page.getByRole("article", { name: cardTitle })).toBeFocused();
    await page.goBack();
    await expect(page).toHaveURL(new RegExp(`/sessions/${sessionS}$`));
    await page
      .getByRole("toolbar", { name: "Tasks" })
      .getByRole("link", { name: new RegExp(cardBTitle) })
      .click();
    await expect(page).toHaveURL(
      new RegExp(`/projects/${projectB.id}/board/cards/${cardBId}$`),
    );
    await expect(page.getByRole("article", { name: cardBTitle })).toBeFocused();
    await page.goBack();
    await expect(page).toHaveURL(new RegExp(`/sessions/${sessionS}$`));

    const fresh = await page.context().newPage();
    await fresh.goto("/#token=e2e-secret");
    await fresh.goto(`/#/sessions/${sessionS}/panel/board/cards/${cardId}`);
    await expect(fresh).toHaveURL(
      new RegExp(`/projects/${projectA.id}/board/cards/${cardId}$`),
    );
    await expect(fresh.getByRole("article", { name: cardTitle })).toBeFocused();
    await fresh.goto(
      `/#/sessions/${sessionS}/panel/board/projects/${projectB.id}/cards/${cardBId}`,
    );
    await expect(fresh).toHaveURL(
      new RegExp(`/projects/${projectB.id}/board/cards/${cardBId}$`),
    );
    await expect(
      fresh.getByRole("article", { name: cardBTitle }),
    ).toBeFocused();

    await fresh.goto(`/#/projects/${projectA.id}/board/cards/${cardId}`);
    await fresh.reload();
    const freshArticle = fresh.getByRole("article", { name: cardTitle });
    await expect(freshArticle).toBeFocused();
    await expect(historicalTaker(freshArticle)).toBeVisible();
    await freshArticle
      .getByRole("button", { name: `More actions ${cardTitle}` })
      .click();
    await fresh.getByRole("menuitem", { name: "Linked sessions" }).click();
    const freshLinked = freshArticle.getByRole("region", {
      name: "Linked sessions",
    });
    await expect(freshLinked.getByRole("listitem")).toHaveCount(3);
    const freshItem = (sessionId: string) =>
      freshLinked.locator(`li:has(a[href="#/sessions/${sessionId}"])`);
    await expect(freshItem(sessionS)).toContainText("Created here");
    await expect(freshItem(sessionS)).toContainText("Taken into chat");
    await expect(freshItem(sessionT)).toContainText(takingTitle);
    await expect(freshItem(sessionT)).toContainText("Taken by agent");
    await expect(freshItem(launchedSessionId)).toContainText("Run");
    await freshItem(sessionS).getByRole("link").click();
    await expect(fresh).toHaveURL(new RegExp(`/sessions/${sessionS}$`));
    await expect(
      fresh.getByRole("toolbar", { name: "Tasks" }).getByRole("link"),
    ).toHaveCount(2);
    await fresh.close();
  } finally {
    const sessions = [sessionS, sessionT, launchedSessionId].filter(Boolean);
    for (const id of sessions) {
      await request.delete(`/v1/sessions/${id}`, { headers: AUTH });
    }
    await request.delete(projectA.detail, { headers: AUTH });
    await request.delete(projectB.detail, { headers: AUTH });
  }
});
