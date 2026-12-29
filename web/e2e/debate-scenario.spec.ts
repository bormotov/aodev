import { expect, test } from "@playwright/test";

import { AUTH } from "./helpers";

test("pauses a Debate, continues with staged edits, publishes, shows history and reuses", async ({
  page,
  request,
}) => {
  async function post(path: string, data: object) {
    const response = await request.post(path, { headers: AUTH, data });
    expect(response.ok(), await response.text()).toBeTruthy();
    return response.json();
  }

  await page.setViewportSize({ width: 1280, height: 900 });
  const info = await (await request.get("/v1/info", { headers: AUTH })).json();
  expect(info.capabilities).toContain("scenario-runs-debate");
  const project = await post(
    `/v1/workspaces/${info.active_workspace_id}/projects`,
    { name: `Debate ${Date.now()}` },
  );
  const projectPath = `/v1/workspaces/${project.workspace_id}/projects/${project.id}`;
  const enabled = await request.patch(projectPath, {
    headers: { ...AUTH, "Content-Type": "application/merge-patch+json" },
    data: { board_enabled: true },
  });
  expect(enabled.ok()).toBeTruthy();
  const agent = await post("/v2/agents", {
    name: `Debate agent ${Date.now()}`,
    backend_id: "conformance",
  });
  const source = await post("/v1/sessions", {
    project_id: project.id,
    agent_participants: [
      { agent_id: agent.id, display_name: "One" },
      { agent_id: agent.id, display_name: "Two" },
      { agent_id: agent.id, display_name: "Three" },
    ],
  });
  const makeCard = (title: string, description: string) =>
    post(`${projectPath}/board/cards`, {
      creation_id: crypto.randomUUID(),
      title,
      description,
      task_type: "debate",
    });

  await page.goto("/#token=e2e-secret");
  await page.goto(`/#/sessions/${source.id}/panel/board`);

  const cardTitle = "Debate publication";
  await page.getByRole("button", { name: "New card" }).click();
  const createForm = page.locator("form.board-create-form");
  await createForm.getByLabel("Card title").fill(cardTitle);
  await createForm
    .getByLabel("Description (optional)")
    .fill("Conformance Debate publication.");
  await createForm.getByLabel("Type").selectOption("debate");
  await createForm.getByRole("button", { name: "Add card" }).click();
  const cardLink = page.getByRole("link", { name: cardTitle });
  await expect(cardLink).toBeVisible();
  await cardLink.click();
  await expect(page).toHaveURL(
    /\/panel\/board\/projects\/[^/]+\/cards\/([^/]+)$/,
  );
  const cardId = /\/cards\/([^/]+)$/.exec(new URL(page.url()).hash)?.[1];
  expect(cardId).toBeTruthy();

  await page.getByRole("button", { name: "Run", exact: true }).click();
  const runForm = page.getByRole("region", { name: "Run" });
  await expect(runForm.getByLabel("Round limit (1–10)")).toHaveValue("3");
  await expect(runForm.getByLabel("Draft holder")).toHaveCount(0);
  await expect(
    runForm.getByLabel("Proposals per participant (1–10)"),
  ).toHaveCount(0);
  await runForm.getByLabel("Round limit (1–10)").fill("2");
  const firstLaunch = page.waitForResponse(
    (res) =>
      res.request().method() === "POST" &&
      new URL(res.url()).pathname.endsWith("/runs"),
  );
  await runForm.getByRole("button", { name: "Run", exact: true }).click();
  const firstResponse = await firstLaunch;
  expect(firstResponse.ok()).toBeTruthy();
  expect(firstResponse.request().postDataJSON()).toMatchObject({
    task_type: "debate",
    max_rounds: 2,
    agent_participants: [
      { agent_id: agent.id, display_name: "One" },
      { agent_id: agent.id, display_name: "Two" },
      { agent_id: agent.id, display_name: "Three" },
    ],
  });
  expect(firstResponse.request().postDataJSON()).not.toHaveProperty(
    "holder_index",
  );
  expect(firstResponse.request().postDataJSON()).not.toHaveProperty(
    "max_proposals",
  );
  const firstRun = await firstResponse.json();
  await expect(page).toHaveURL(new RegExp(`/sessions/${firstRun.session_id}$`));

  const debateRegion = page
    .getByRole("region", { name: "Debate result" })
    .first();
  await expect(
    debateRegion.getByText(/Debate · round 1 of 2 · Waiting/),
  ).toBeVisible({ timeout: 20_000 });
  await expect(debateRegion.getByText("Use a single queue")).toBeVisible();
  await expect(
    debateRegion.getByText("Too costly to maintain").first(),
  ).toBeVisible();
  await expect(
    debateRegion
      .getByText("A phased rollout limits cost and contention.")
      .first(),
  ).toBeVisible();
  await expect(
    debateRegion.getByText(
      "Edits are staged locally. Only Continue saves them.",
    ),
  ).toBeVisible();

  await debateRegion.getByRole("button", { name: "Add constraint" }).click();
  await debateRegion.getByLabel("Constraint 1").fill("Use existing equipment");
  const continuation = page.waitForResponse(
    (res) =>
      res.request().method() === "POST" &&
      new URL(res.url()).pathname.endsWith("/debate/continue"),
  );
  await debateRegion.getByRole("button", { name: "Continue" }).click();
  const continuationResponse = await continuation;
  expect(continuationResponse.ok()).toBeTruthy();
  expect(continuationResponse.request().postDataJSON()).toEqual({
    round: 1,
    closures: [],
    constraints: ["Use existing equipment"],
    questions: [],
  });

  await expect(
    debateRegion.getByRole("heading", { name: "Debate result" }),
  ).toBeVisible({ timeout: 20_000 });
  await expect(
    debateRegion.getByText(/Stopped at the round limit\./),
  ).toBeVisible();
  await expect(debateRegion.getByText("Adopt a phased rollout")).toBeVisible();
  await expect(
    debateRegion
      .getByText("Added in the final round and not yet examined.")
      .first(),
  ).toBeVisible();
  await expect(
    debateRegion.getByText("A dedicated queue costs more").first(),
  ).toBeVisible();
  await expect(
    debateRegion.getByText("Use existing equipment").first(),
  ).toBeVisible();
  await expect(
    debateRegion.getByText(/Withdrawn by One \(agent\) · round 1/),
  ).toBeVisible();
  await expect(
    debateRegion.getByRole("button", { name: "Continue" }),
  ).toHaveCount(0);
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth),
  ).toBeLessThanOrEqual(1280);

  await page.goto(`/#/sessions/${source.id}/panel/board/cards/${cardId}`);
  await expect(page.getByRole("heading", { name: cardTitle })).toBeVisible();
  await page.getByText("Debate result", { exact: true }).first().click();
  await expect(page.getByText("Adopt a phased rollout").first()).toBeVisible();

  const reuseCard = await makeCard(
    "Debate reuse",
    "Conformance Debate reference.",
  );
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto(`/#/sessions/${source.id}/panel/board/cards/${reuseCard.id}`);
  await page.getByRole("button", { name: "Run", exact: true }).click();
  const reuseForm = page.getByRole("region", { name: "Run" });
  const picker = reuseForm.getByLabel("Attach a project result");
  await expect(picker.locator("option")).toHaveCount(2);
  await picker.selectOption({ index: 1 });
  const reuseLaunch = page.waitForResponse(
    (res) =>
      res.request().method() === "POST" &&
      new URL(res.url()).pathname.endsWith("/runs"),
  );
  await reuseForm.getByRole("button", { name: "Run", exact: true }).click();
  const reuseResponse = await reuseLaunch;
  expect(reuseResponse.ok()).toBeTruthy();
  expect(reuseResponse.request().postDataJSON()).toMatchObject({
    task_type: "debate",
    max_rounds: 3,
    input_result_id: expect.any(String),
  });
  const reuseRun = await reuseResponse.json();
  await expect(page).toHaveURL(new RegExp(`/sessions/${reuseRun.session_id}$`));
  const reuseRegion = page
    .getByRole("region", { name: "Debate result" })
    .first();
  await expect(
    reuseRegion.getByRole("heading", { name: "Debate result" }),
  ).toBeVisible({ timeout: 20_000 });
  await expect(
    reuseRegion.getByText(
      /Stopped because the round added no new arguments or ideas\./,
    ),
  ).toBeVisible();
  await expect(
    reuseRegion.getByText("Referenced rollout plan").first(),
  ).toBeVisible();
  await expect(
    page.getByText("Conformance Debate reference.").first(),
  ).toBeVisible();
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth),
  ).toBeLessThanOrEqual(390);
});
