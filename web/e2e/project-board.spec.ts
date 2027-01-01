import { expect, test } from "@playwright/test";

import { AUTH, seedAgent } from "./helpers";

test("opens the session panel, takes a card, and restores it after reload", async ({
  page,
  request,
}) => {
  const projectName = `Panel planning ${Date.now()}`;
  const cardTitle = "Review launch notes";
  await page.goto("/#token=e2e-secret");
  await page.getByRole("link", { name: "Projects" }).click();
  await page.getByRole("button", { name: "Create project" }).click();
  await page.getByLabel("Project name").fill(projectName);
  await page.getByRole("button", { name: "Save", exact: true }).click();

  const boardSwitch = page.getByRole("switch", { name: "Enable Kanban board" });
  await expect(boardSwitch).not.toBeChecked();
  await boardSwitch.press("Space");
  await expect(boardSwitch).toBeChecked();
  await expect(boardSwitch).toBeFocused();
  await page.getByRole("button", { name: "Save", exact: true }).click();

  const info = await (await request.get("/v1/info", { headers: AUTH })).json();
  const projects = await (
    await request.get(`/v1/workspaces/${info.active_workspace_id}/projects`, {
      headers: AUTH,
    })
  ).json();
  const project = projects.items.find(
    (item: { name: string }) => item.name === projectName,
  );
  expect(project).toBeTruthy();
  const runsSupported = info.capabilities.includes("project-board-runs");
  const agent = runsSupported
    ? await (
        await request.post("/v2/agents", {
          headers: AUTH,
          data: {
            name: `Board writer ${Date.now()}`,
            backend_id: "conformance",
          },
        })
      ).json()
    : undefined;
  const sessionResponse = await request.post("/v1/sessions", {
    headers: AUTH,
    data: {
      project_id: project.id,
      ...(!agent ? { backend_id: "conformance" } : {}),
      ...(agent ? { agent_id: agent.id } : {}),
    },
  });
  expect(sessionResponse.ok()).toBeTruthy();
  const session = await sessionResponse.json();

  async function setPanel(
    toggle: ReturnType<typeof page.getByRole>,
    open: boolean,
  ) {
    const persisted = page.waitForResponse((response) => {
      const request = response.request();
      return (
        request.method() === "PATCH" &&
        response.url().endsWith(`/v1/sessions/${session.id}`) &&
        request.postDataJSON()?.panel?.open === open
      );
    });
    await toggle.click();
    expect((await persisted).ok()).toBeTruthy();
  }

  await page.goto(`/#/sessions/${session.id}`);
  await expect(page).toHaveURL(new RegExp(`/sessions/${session.id}$`));
  await setPanel(page.getByRole("button", { name: "Open panel" }), true);
  await expect(page).toHaveURL(/\/panel\/board$/);
  let panel = page.getByRole("tabpanel");
  await expect(panel.getByRole("heading", { name: "Backlog" })).toBeVisible();
  const backlog = panel.getByRole("region", { name: "Backlog" });
  const heading = backlog.getByRole("heading", { name: "Backlog" });
  const rename = backlog.getByRole("button", {
    name: "Rename column “Backlog”",
  });
  await expect(rename.locator("svg path")).toBeVisible();
  await expect(heading).toHaveCSS("margin-block", "0px");
  const headingBox = await heading.boundingBox();
  const renameBox = await rename.boundingBox();
  if (!headingBox || !renameBox) throw new Error("Missing column heading");
  expect(
    Math.abs(
      headingBox.y +
        headingBox.height / 2 -
        (renameBox.y + renameBox.height / 2),
    ),
  ).toBeLessThanOrEqual(1);

  await setPanel(
    page.getByRole("button", { name: "Close panel" }).first(),
    false,
  );
  await expect(page.getByRole("tabpanel")).toHaveCount(0);
  await expect(page).toHaveURL(new RegExp(`/sessions/${session.id}$`));
  await setPanel(page.getByRole("button", { name: "Open panel" }), true);
  panel = page.getByRole("tabpanel");
  await setPanel(page.locator(".session-panel-close"), false);
  await expect(page.getByRole("tabpanel")).toHaveCount(0);
  await expect(page).toHaveURL(new RegExp(`/sessions/${session.id}$`));
  await setPanel(page.getByRole("button", { name: "Open panel" }), true);
  panel = page.getByRole("tabpanel");
  await expect(panel.getByRole("heading", { name: "Backlog" })).toBeVisible();

  await panel.getByRole("button", { name: "New card" }).click();
  await page.getByLabel("Card title").fill(cardTitle);
  await page
    .getByLabel("Description (optional)")
    .fill("Keep this exact run brief.");
  await page.getByRole("button", { name: "Add card" }).click();
  const take = backlog.getByRole("button", { name: "Take", exact: true });
  await expect(take.locator("svg path")).toBeVisible();
  await expect(
    backlog.getByRole("heading", { level: 3, name: cardTitle }),
  ).toHaveCSS("margin-block", "0px");
  await take.click();
  const inProgress = panel.getByRole("region", { name: "In progress" });
  const card = inProgress.getByRole("link", { name: cardTitle, exact: true });
  await expect(card).toBeVisible();
  await card.click();
  await expect(page).toHaveURL(
    /\/panel\/board\/projects\/[^/]+\/cards\/[^/]+$/,
  );
  await expect(panel.getByRole("heading", { name: cardTitle })).toBeVisible();

  await page.reload();
  await expect(page.getByRole("tab", { name: "Board" })).toHaveAttribute(
    "aria-selected",
    "true",
  );
  await expect(
    page.getByRole("tabpanel").getByRole("heading", { name: cardTitle }),
  ).toBeVisible();
  await expect(
    page.getByRole("tabpanel").getByText("In progress", { exact: true }),
  ).toBeVisible();

  if (runsSupported && agent) {
    await page.getByRole("button", { name: "Run" }).click();
    const runDialog = page.getByRole("region", { name: "Run" });
    await expect(
      runDialog.getByRole("combobox", { name: "Agent", exact: true }),
    ).toHaveValue(agent.id);
    await runDialog.getByRole("button", { name: "Run" }).click();
    await expect(page).not.toHaveURL(
      new RegExp(`/sessions/${session.id}(?:/|$)`),
    );
    const launchedSessionId = /\/sessions\/([^/]+)/.exec(
      new URL(page.url()).hash,
    )?.[1];
    expect(launchedSessionId).toBeTruthy();
    const launched = await (
      await request.get(`/v1/sessions/${launchedSessionId}`, { headers: AUTH })
    ).json();
    expect(launched.project_id).toBe(project.id);
    expect(
      launched.session_participants.filter(
        (item: { kind: string }) => item.kind === "agent",
      ),
    ).toHaveLength(1);
    const messages = await (
      await request.get(`/v1/sessions/${launchedSessionId}/messages`, {
        headers: AUTH,
      })
    ).json();
    expect(messages.items[0].content).toEqual([
      { type: "text", text: "Keep this exact run brief." },
    ]);
    const original = await (
      await request.get(`/v1/sessions/${session.id}`, { headers: AUTH })
    ).json();
    expect(
      original.session_participants.filter(
        (item: { kind: string }) => item.kind === "agent",
      ),
    ).toHaveLength(1);
  }

  await page.goto(`/#/projects/${project.id}/board`);
  const boardCard = page.getByRole("article", { name: cardTitle });
  if (info.capabilities.includes("task-result-history")) {
    await expect(boardCard.getByText("First taken by human")).toBeVisible();
  } else {
    const taker = boardCard.getByRole("img", { name: "Taken by human" });
    await expect(taker).toBeVisible();
    await expect(taker).toHaveAttribute("title", "Taken by human");
  }
  const typeIcon = boardCard.locator(".project-board-card-type svg");
  const menuIcon = boardCard
    .getByRole("button", { name: `More actions ${cardTitle}` })
    .locator("svg");
  await expect(typeIcon).toBeVisible();
  const typeBox = await typeIcon.boundingBox();
  const menuBox = await menuIcon.boundingBox();
  if (!typeBox || !menuBox) throw new Error("Missing card heading icon");
  expect(
    Math.abs(typeBox.y + typeBox.height / 2 - (menuBox.y + menuBox.height / 2)),
  ).toBeLessThanOrEqual(1);
});

test("launches Ideas, reloads the ranked result, reuses it, and stops a run on mobile", async ({
  page,
  request,
}) => {
  async function post(path: string, data: object) {
    const response = await request.post(path, { headers: AUTH, data });
    expect(response.ok(), await response.text()).toBeTruthy();
    return response.json();
  }
  const info = await (await request.get("/v1/info", { headers: AUTH })).json();
  const project = await post(
    `/v1/workspaces/${info.active_workspace_id}/projects`,
    { name: `Ideas ${Date.now()}` },
  );
  const projectPath = `/v1/workspaces/${project.workspace_id}/projects/${project.id}`;
  const enabled = await request.patch(projectPath, {
    headers: { ...AUTH, "Content-Type": "application/merge-patch+json" },
    data: { board_enabled: true },
  });
  expect(enabled.ok()).toBeTruthy();
  const agent = await post("/v2/agents", {
    name: `Ideas reviewer ${Date.now()}`,
    backend_id: "conformance",
  });
  const source = await post("/v1/sessions", {
    project_id: project.id,
    agent_participants: [
      { agent_id: agent.id, display_name: "First" },
      { agent_id: agent.id, display_name: "Second" },
    ],
  });
  const cards = `${projectPath}/board/cards`;
  const makeCard = (title: string, description: string, task_type: string) =>
    post(cards, {
      creation_id: crypto.randomUUID(),
      title,
      description,
      task_type,
    });
  const ideas = await makeCard("Compare options", "Propose a rollout", "ideas");
  const task = await makeCard("Implement outcome", "Plan the rollout", "task");
  const slow = await makeCard("Slow Ideas", "/slow", "ideas");

  await page.goto("/#token=e2e-secret");
  async function openRun(card: { id: string }) {
    await page.goto(`/#/sessions/${source.id}/panel/board/cards/${card.id}`);
    await page
      .getByRole("tabpanel")
      .getByRole("button", { name: "Run", exact: true })
      .click();
    return page.getByRole("region", { name: "Run" });
  }

  async function expectRightAlignedRun(
    region: Awaited<ReturnType<typeof openRun>>,
  ) {
    const row = region.locator(".final-actions");
    const cancel = row.getByRole("button", { name: "Cancel" });
    const add = region.getByRole("button", { name: "Add agent" });
    await expect(row.getByRole("button", { name: "Run" })).toBeVisible();
    await expect(add).toBeVisible();
    const rowBox = await row.boundingBox();
    const cancelBox = await cancel.boundingBox();
    const addBox = await add.boundingBox();
    if (!rowBox || !cancelBox || !addBox)
      throw new Error("Missing Board Run actions");
    expect(cancelBox.x + cancelBox.width).toBeCloseTo(rowBox.x + rowBox.width);
    expect(addBox.x + addBox.width).toBeCloseTo(rowBox.x + rowBox.width);
    expect(addBox.y).toBeLessThan(rowBox.y);
  }

  const first = await openRun(ideas);
  await expectRightAlignedRun(first);
  await expect(
    first.getByLabel("Proposals per participant (1–10)"),
  ).toHaveValue("3");
  await first.getByLabel("Proposals per participant (1–10)").fill("2");
  await first.getByRole("button", { name: "Run", exact: true }).click();
  await expect(
    page.getByRole("heading", { name: "#1 · Start with a small pilot" }),
  ).toHaveCount(2);
  await expect(page.getByText("Needs a pilot", { exact: true })).toHaveCount(2);
  await page.reload();
  await expect(
    page.getByRole("heading", { name: "#1 · Start with a small pilot" }),
  ).toHaveCount(2);

  const reuse = await openRun(task);
  const picker = reuse.getByLabel("Attach a project result");
  await expect(picker.locator("option")).toHaveCount(2);
  await picker.selectOption({ index: 1 });
  const launch = page.waitForResponse(
    (res) => res.request().method() === "POST" && res.url().endsWith("/runs"),
  );
  await reuse.getByRole("button", { name: "Run", exact: true }).click();
  const launched = await launch;
  expect(launched.ok()).toBeTruthy();
  expect(launched.request().postDataJSON()).toMatchObject({
    input_result_id: expect.any(String),
  });
  const attachedSession = await launched.json();
  await expect(page).toHaveURL(
    new RegExp(`/sessions/${attachedSession.session_id}$`),
  );

  await page.setViewportSize({ width: 390, height: 844 });
  const narrow = await openRun(slow);
  await expectRightAlignedRun(narrow);
  await narrow.getByRole("button", { name: "Run", exact: true }).click();
  const progress = page.getByRole("region", { name: "Ideas result" });
  await expect(progress.getByText(/Ideas · Proposal/)).toBeVisible();
  await progress.getByRole("button", { name: "Stop", exact: true }).click();
  await expect(progress.getByText("Ideas run stopped.")).toBeVisible();
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth),
  ).toBeLessThanOrEqual(390);
});

test("launches from the project board and shows the linked chat after returning", async ({
  page,
  request,
}) => {
  const agent = await seedAgent(request, "Project board writer");
  const info = await (await request.get("/v1/info", { headers: AUTH })).json();
  const collection = `/v1/workspaces/${info.active_workspace_id}/projects`;
  const created = await request.post(collection, {
    headers: AUTH,
    data: { name: "Board without a chat" },
  });
  expect(created.ok()).toBeTruthy();
  const { id: project } = await created.json();
  const detail = `${collection}/${project}`;
  const patched = await request.patch(detail, {
    headers: { ...AUTH, "Content-Type": "application/merge-patch+json" },
    data: { board_enabled: true },
  });
  expect(patched.ok()).toBeTruthy();
  const posted = await request.post(`${detail}/board/cards`, {
    headers: AUTH,
    data: {
      creation_id: "from-project",
      title: "Write release notes",
      description:
        "Draft release notes\nSummary\nChanges\nExamples\nUpgrade notes\nClosing",
      task_type: "task",
    },
  });
  expect(posted.ok()).toBeTruthy();
  const { id: card } = await posted.json();

  await page.setViewportSize({ width: 390, height: 840 });
  await page.goto("/#token=e2e-secret");
  const cardHash = `#/projects/${project}/board/cards/${card}`;
  await page.goto(`/${cardHash}`);
  const selected = page.getByRole("article", { name: "Write release notes" });
  await expect(selected).toBeFocused();
  const addCard = page.getByRole("button", { name: "Add card" });
  await expect(addCard).toHaveAttribute("title", "Add card to Backlog");
  await expect(addCard.locator("svg path")).toBeVisible();
  await expect(
    selected.getByRole("button", { name: /More actions/ }).locator("svg path"),
  ).toBeVisible();
  const expand = selected.getByRole("button", {
    name: "Show full description",
  });
  await expect(expand.locator("svg path")).toBeVisible();
  await expand.click();
  await expect(
    selected.getByRole("button", { name: "Show less" }),
  ).toHaveAttribute("aria-expanded", "true");
  const launch = selected.getByRole("button", { name: "Run" });
  await launch.click();
  const modal = page.getByRole("dialog", { name: "Run “Write release notes”" });
  const confirm = modal.getByRole("button", { name: "Run", exact: true });
  await expect(confirm).toBeDisabled();
  await expect(
    modal.getByRole("combobox", { name: "Agent", exact: true }),
  ).toHaveCount(0);
  await page.keyboard.press("Escape");
  await expect(launch).toBeFocused();
  await expect(modal).toHaveCount(0);

  await launch.click();
  await modal.getByRole("button", { name: "Add agent" }).click();
  await modal
    .getByRole("combobox", { name: "Agent", exact: true })
    .selectOption(agent.id);
  const launched = page.waitForResponse(
    (response) =>
      response.request().method() === "POST" &&
      response.url().endsWith(`/cards/${card}/runs`) &&
      response.ok(),
  );
  await confirm.click();
  const result = await (await launched).json();
  await expect(page).toHaveURL(new RegExp(`/sessions/${result.session_id}$`));
  await expect(
    page.getByRole("textbox", { name: "Message", exact: true }),
  ).toBeEnabled();
  await page.goBack();
  await expect(
    selected.getByRole("button", { name: /Working on: Project board writer/ }),
  ).toBeVisible();
  const linked = selected.getByRole("link", { name: /.+ · .+/ });
  await expect(linked.locator("svg path")).toBeVisible();
  await expect(selected).toBeFocused();
  await expect(linked).toHaveAttribute(
    "href",
    `#/sessions/${result.session_id}`,
  );
  await linked.click();
  await expect(page).toHaveURL(new RegExp(`/sessions/${result.session_id}$`));

  await page.getByRole("button", { name: "Open panel" }).click();
  await expect(page).toHaveURL(/\/panel\/board$/);
  const panel = page.getByRole("tabpanel");
  await panel
    .getByRole("link", { name: "Write release notes", exact: true })
    .click();
  await expect(page).toHaveURL(/\/panel\/board\/projects\/[^/]+\/cards\/.+$/);
  const worker = panel.getByRole("button", {
    name: /Working on: Project board writer/,
  });
  await expect(worker).toBeVisible();
  await worker.press("Space");
  await expect(panel.getByText(/Started by Human/)).toBeVisible();
  await panel.getByRole("button", { name: "Run", exact: true }).click();
  const panelDialog = page.getByRole("dialog", {
    name: "Run “Write release notes”",
  });
  await expect(
    panelDialog.getByRole("combobox", { name: "Agent", exact: true }),
  ).toHaveValue(agent.id);
  await page.keyboard.press("Escape");

  await page.goto(`/#/projects/${project}/board/cards/${card}`);
  const projectCard = page.getByRole("article", {
    name: "Write release notes",
  });
  await projectCard.getByRole("button", { name: "Run" }).click();
  const projectDialog = page.getByRole("dialog", {
    name: "Run “Write release notes”",
  });
  await expect(
    projectDialog.getByRole("button", { name: "Add agent" }),
  ).toBeVisible();
  await expect(
    projectDialog.getByRole("combobox", { name: "Agent", exact: true }),
  ).toHaveCount(0);
  await expect(
    projectDialog.getByRole("button", { name: "Run", exact: true }),
  ).toBeDisabled();
});
