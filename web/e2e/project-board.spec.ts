import { expect, test } from "@playwright/test";

import { AUTH } from "./helpers";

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

  await page.goto(`/#/sessions/${session.id}`);
  await expect(page).toHaveURL(new RegExp(`/sessions/${session.id}$`));
  await page.getByRole("button", { name: "Open panel" }).click();
  await expect(page).toHaveURL(/\/panel\/board$/);
  let panel = page.getByRole("tabpanel");
  await expect(panel.getByRole("heading", { name: "Backlog" })).toBeVisible();

  await page.getByRole("button", { name: "Close panel" }).first().click();
  await expect(page.getByRole("tabpanel")).toHaveCount(0);
  await expect(page).toHaveURL(new RegExp(`/sessions/${session.id}$`));
  await page.getByRole("button", { name: "Open panel" }).click();
  panel = page.getByRole("tabpanel");
  await page.locator(".session-panel-close").click();
  await expect(page.getByRole("tabpanel")).toHaveCount(0);
  await page.getByRole("button", { name: "Open panel" }).click();
  panel = page.getByRole("tabpanel");
  await expect(panel.getByRole("heading", { name: "Backlog" })).toBeVisible();

  await panel.getByRole("button", { name: "New card" }).click();
  await page.getByLabel("Card title").fill(cardTitle);
  await page
    .getByLabel("Description (optional)")
    .fill("Keep this exact run brief.");
  await page.getByRole("button", { name: "Add card" }).click();
  const backlog = panel.getByRole("region", { name: "Backlog" });
  await backlog.getByRole("button", { name: "Take" }).click();
  const inProgress = panel.getByRole("region", { name: "In progress" });
  const card = inProgress.getByRole("link", { name: cardTitle });
  await expect(card).toBeVisible();
  await card.click();
  await expect(page).toHaveURL(/\/panel\/board\/cards\/[^/]+$/);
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
    await expect(runDialog.getByLabel("Agent")).toHaveValue(agent.id);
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
});
