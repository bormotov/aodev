import { expect, test } from "@playwright/test";

import { AUTH } from "./helpers";

test("opens the OpenSpec tab, selects a change, and starts an action", async ({
  page,
  request,
}) => {
  const info = await (await request.get("/v1/info", { headers: AUTH })).json();
  expect(info.capabilities).toContain("openspec");
  const workspace = info.active_workspace_id;

  const created = await request.post(`/v1/workspaces/${workspace}/projects`, {
    headers: AUTH,
    data: {
      name: `OpenSpec panel ${Date.now()}`,
      directory: "openspec-fixture",
    },
  });
  expect(created.ok()).toBeTruthy();
  const project = await created.json();
  const enabled = await request.patch(
    `/v1/workspaces/${workspace}/projects/${project.id}`,
    {
      headers: { ...AUTH, "Content-Type": "application/merge-patch+json" },
      data: { openspec_enabled: true },
    },
  );
  expect(enabled.ok()).toBeTruthy();

  const sessionResponse = await request.post("/v1/sessions", {
    headers: AUTH,
    data: { backend_id: "conformance", project_id: project.id },
  });
  expect(sessionResponse.ok()).toBeTruthy();
  const session = await sessionResponse.json();

  await page.goto("/#token=e2e-secret");
  await page.goto(`/#/sessions/${session.id}`);
  await page.getByRole("button", { name: "Open panel" }).click();
  await page.getByRole("tab", { name: "OpenSpec" }).click();
  await expect(page).toHaveURL(/\/panel\/openspec$/);

  const panel = page.getByRole("tabpanel");
  await expect(panel.getByText("add-greeting")).toBeVisible();
  await panel.getByRole("link", { name: "add-greeting" }).click();
  await expect(page).toHaveURL(/\/panel\/openspec\/changes\/add-greeting$/);
  await expect(
    panel.getByRole("heading", { name: "add-greeting" }),
  ).toBeVisible();
  await expect(panel.getByText("First step")).toBeVisible();

  await panel.getByRole("button", { name: "Continue" }).click();
  await expect(page.getByText("/opsx-continue add-greeting")).toBeVisible();

  await page.reload();
  await expect(page.getByRole("tab", { name: "OpenSpec" })).toHaveAttribute(
    "aria-selected",
    "true",
  );
  await expect(
    page.getByRole("tabpanel").getByRole("heading", { name: "add-greeting" }),
  ).toBeVisible();
});
