import { expect, test } from "@playwright/test";
import { AUTH, seedSession } from "./helpers";

test("moves one open session from projectless to A, B and back after reload", async ({
  page,
  request,
}) => {
  const info = await (await request.get("/v1/info", { headers: AUTH })).json();
  expect(info.capabilities).toContain("session-project-move");
  const workspaceId = info.active_workspace_id as string;
  const projectPath = `/v1/workspaces/${workspaceId}/projects`;
  const projectA = await (
    await request.post(projectPath, {
      headers: AUTH,
      data: { name: `Move A ${Date.now()}`, directory: null },
    })
  ).json();
  const projectB = await (
    await request.post(projectPath, {
      headers: AUTH,
      data: { name: `Move B ${Date.now()}`, directory: null },
    })
  ).json();
  const session = await seedSession(request);
  const sessionPath = `/v1/sessions/${session.id}`;
  const sessionRow = page.locator(
    `li.session-tree-node:has(a[href="#/sessions/${session.id}"])`,
  );
  const moveTo = async (destination: string) => {
    await sessionRow.locator(".session-row").hover();
    await sessionRow.locator(".session-overflow button").click();
    await page.getByRole("menuitem", { name: "Move to" }).click();
    await page
      .getByRole("menuitem", { name: destination, exact: true })
      .click();
  };

  await page.goto("/#token=e2e-secret");
  await page.goto(`/#/sessions/${session.id}`);
  await expect(
    page
      .locator(".project-group.projectless")
      .locator(`a[href="#/sessions/${session.id}"]`),
  ).toBeVisible();
  await moveTo(projectA.name);
  await expect
    .poll(
      async () =>
        (await (await request.get(sessionPath, { headers: AUTH })).json())
          .project_id,
    )
    .toBe(projectA.id);
  await expect(
    page.locator(`.project-group:has(a[href="#/sessions/${session.id}"])`),
  ).toContainText(projectA.name);

  await moveTo(projectB.name);
  await expect
    .poll(
      async () =>
        (await (await request.get(sessionPath, { headers: AUTH })).json())
          .project_id,
    )
    .toBe(projectB.id);
  await moveTo("No project");
  await expect
    .poll(
      async () =>
        (await (await request.get(sessionPath, { headers: AUTH })).json())
          .project_id,
    )
    .toBeNull();

  await page.reload();
  await expect(
    page
      .locator(".project-group.projectless")
      .locator(`a[href="#/sessions/${session.id}"]`),
  ).toBeVisible();
  await request.delete(sessionPath, { headers: AUTH });
  await request.delete(`${projectPath}/${projectA.id}`, { headers: AUTH });
  await request.delete(`${projectPath}/${projectB.id}`, { headers: AUTH });
});
