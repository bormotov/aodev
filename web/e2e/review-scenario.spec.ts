import { expect, test } from "@playwright/test";

import { AUTH } from "./helpers";

test("creates a Review card, revises it, closes a blocker, publishes, reuses and stops", async ({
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
  expect(info.capabilities).toContain("scenario-runs-review");
  const project = await post(
    `/v1/workspaces/${info.active_workspace_id}/projects`,
    { name: `Review ${Date.now()}` },
  );
  const projectPath = `/v1/workspaces/${project.workspace_id}/projects/${project.id}`;
  const enabled = await request.patch(projectPath, {
    headers: { ...AUTH, "Content-Type": "application/merge-patch+json" },
    data: { board_enabled: true },
  });
  expect(enabled.ok()).toBeTruthy();
  const agent = await post("/v2/agents", {
    name: `Review agent ${Date.now()}`,
    backend_id: "conformance",
  });
  const source = await post("/v1/sessions", {
    project_id: project.id,
    agent_participants: [
      { agent_id: agent.id, display_name: "Reviewer" },
      { agent_id: agent.id, display_name: "Holder" },
    ],
  });
  const cardsPath = `${projectPath}/board/cards`;
  const makeCard = (title: string, description: string) =>
    post(cardsPath, {
      creation_id: crypto.randomUUID(),
      title,
      description,
      task_type: "review",
    });

  await page.goto("/#token=e2e-secret");
  await page.goto(`/#/sessions/${source.id}/panel/board`);

  const publicationTitle = "Review publication";
  await page.getByRole("button", { name: "New card" }).click();
  const createForm = page.locator("form.board-create-form");
  await createForm.getByLabel("Card title").fill(publicationTitle);
  await createForm
    .getByLabel("Description (optional)")
    .fill("Conformance Review publication.");
  await createForm.getByLabel("Type").selectOption("review");
  await createForm.getByRole("button", { name: "Add card" }).click();
  const cardLink = page.getByRole("link", { name: publicationTitle });
  await expect(cardLink).toBeVisible();
  await cardLink.click();
  await expect(page).toHaveURL(
    /\/panel\/board\/projects\/[^/]+\/cards\/([^/]+)$/,
  );
  const cardId = /\/cards\/([^/]+)$/.exec(new URL(page.url()).hash)?.[1];
  expect(cardId).toBeTruthy();

  await page.getByRole("button", { name: "Run", exact: true }).click();
  const runForm = page.getByRole("region", { name: "Run" });
  await runForm.getByLabel("Draft holder").selectOption({ label: "Holder" });
  await runForm.getByLabel("Round limit (1–10)").fill("1");
  const firstLaunch = page.waitForResponse(
    (res) =>
      res.request().method() === "POST" &&
      new URL(res.url()).pathname.endsWith("/runs"),
  );
  await runForm.getByRole("button", { name: "Run", exact: true }).click();
  const firstResponse = await firstLaunch;
  expect(firstResponse.ok()).toBeTruthy();
  expect(firstResponse.request().postDataJSON()).toMatchObject({
    task_type: "review",
    holder_index: 1,
    max_rounds: 1,
  });
  const firstRun = await firstResponse.json();
  await expect(page).toHaveURL(new RegExp(`/sessions/${firstRun.session_id}$`));

  const reviewRegion = page
    .getByRole("region", { name: "Review result" })
    .first();
  await expect(
    reviewRegion.getByText(/Review · round 1 of 1 · Revision/),
  ).toBeVisible();
  const comments = reviewRegion.getByRole("region", { name: "Comments" });
  const firstThread = comments
    .locator("ul.review-threads > li")
    .filter({ hasText: "First blocker" });
  const secondThread = comments
    .locator("ul.review-threads > li")
    .filter({ hasText: "Second blocker" });
  await expect(firstThread).toBeVisible();
  await expect(secondThread).toBeVisible();
  await expect(
    firstThread.getByText(
      "Closing accepts the risk and records your decision.",
    ),
  ).toBeVisible();
  const closeFirst = firstThread.getByRole("button", { name: "Close" });
  await expect(closeFirst).toBeEnabled();
  await closeFirst.click();
  await expect(firstThread.getByText(/Accepted risk by/)).toBeVisible();

  await expect(
    reviewRegion.getByRole("heading", { name: "Final draft" }),
  ).toBeVisible({ timeout: 20_000 });
  await expect(
    reviewRegion.getByRole("heading", { name: "Final draft" }).locator(".."),
  ).toContainText("Conformance Review revised.");
  const accepted = reviewRegion.getByRole("region", {
    name: "Accepted risks",
  });
  const open = reviewRegion.getByRole("region", {
    name: "Open disagreements",
  });
  await expect(accepted).toContainText("First blocker");
  await expect(accepted).toContainText("Accepted risk by");
  await expect(open).toContainText("Second blocker");
  await expect(open).not.toContainText("Accepted risk by");
  await expect(
    reviewRegion.getByText("Addressed in the revision."),
  ).toHaveCount(2);
  await expect(
    reviewRegion.getByText("Draft holder: Holder · 1 round"),
  ).toBeVisible();
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth),
  ).toBeLessThanOrEqual(1280);

  const reuseCard = await makeCard(
    "Review reuse",
    "Conformance Review with published reference.",
  );
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto(`/#/sessions/${source.id}/panel/board/cards/${reuseCard.id}`);
  await page.getByRole("button", { name: "Run", exact: true }).click();
  const reuseForm = page.getByRole("region", { name: "Run" });
  const picker = reuseForm.getByLabel("Attach a project result");
  await expect(picker.locator("option")).toHaveCount(2);
  await picker.selectOption({ index: 1 });
  await reuseForm.getByLabel("Round limit (1–10)").fill("1");
  const reuseLaunch = page.waitForResponse(
    (res) =>
      res.request().method() === "POST" &&
      new URL(res.url()).pathname.endsWith("/runs"),
  );
  await reuseForm.getByRole("button", { name: "Run", exact: true }).click();
  const reuseResponse = await reuseLaunch;
  expect(reuseResponse.ok()).toBeTruthy();
  expect(reuseResponse.request().postDataJSON()).toMatchObject({
    input_result_id: expect.any(String),
    max_rounds: 1,
  });
  const reuseRun = await reuseResponse.json();
  await expect(page).toHaveURL(new RegExp(`/sessions/${reuseRun.session_id}$`));
  const reuseRegion = page
    .getByRole("region", { name: "Review result" })
    .first();
  await expect(
    reuseRegion.getByRole("heading", { name: "Final draft" }),
  ).toBeVisible({ timeout: 15_000 });
  await expect(
    reuseRegion.getByRole("heading", { name: "Final draft" }).locator(".."),
  ).toContainText("Conformance Review with published reference.");
  await expect(
    reuseRegion.getByRole("region", { name: "Open disagreements" }),
  ).toContainText("None.");
  await expect(
    reuseRegion.getByRole("region", { name: "Accepted risks" }),
  ).toContainText("None.");
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth),
  ).toBeLessThanOrEqual(390);

  const stopCard = await makeCard("Review stop", "Conformance Review stopped.");
  await page.goto(`/#/sessions/${source.id}/panel/board/cards/${stopCard.id}`);
  await page.getByRole("button", { name: "Run", exact: true }).click();
  const stopForm = page.getByRole("region", { name: "Run" });
  await stopForm.getByLabel("Round limit (1–10)").fill("1");
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth),
  ).toBeLessThanOrEqual(390);
  const stopLaunch = page.waitForResponse(
    (res) =>
      res.request().method() === "POST" &&
      new URL(res.url()).pathname.endsWith("/runs"),
  );
  await stopForm.getByRole("button", { name: "Run", exact: true }).click();
  const stopResponse = await stopLaunch;
  expect(stopResponse.ok()).toBeTruthy();
  const stopRun = await stopResponse.json();
  await expect(page).toHaveURL(new RegExp(`/sessions/${stopRun.session_id}$`));
  const stopRegion = page
    .getByRole("region", { name: "Review result" })
    .first();
  await expect(
    stopRegion.getByText(/Review · round 1 of 1 · Revision/),
  ).toBeVisible();
  const stopButton = stopRegion.getByRole("button", { name: "Stop" });
  await expect(stopButton).toBeVisible();
  await stopButton.click();
  await expect(stopRegion.getByText("Review run stopped.")).toBeVisible();
  await expect(
    stopRegion.getByRole("heading", { name: "Final draft" }),
  ).toHaveCount(0);
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth),
  ).toBeLessThanOrEqual(390);
});
