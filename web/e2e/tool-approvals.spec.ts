import { expect, test } from "@playwright/test";

import { resetSessions, seedSession } from "./helpers";

test.beforeEach(async ({ request }) => {
  await resetSessions(request);
});

test("recovers, answers, reuses and revokes a tool approval", async ({
  page,
  request,
}) => {
  const session = await seedSession(request);
  await page.goto("/#token=e2e-secret");
  await page.getByRole("link", { name: /Untitled/ }).click();
  const composer = page.getByLabel("Message", { exact: true });
  await composer.fill("//approval echo-a");
  await composer.press("Enter");

  const approval = page.getByRole("region", { name: "Tool approval request" });
  await expect(approval).toContainText("Allow echo?");
  await page.reload();
  await expect(approval).toContainText("Allow echo?");
  await approval.getByRole("button", { name: "Allow in this chat" }).click();
  await expect(approval).toHaveCount(0);
  await expect(page.getByText("Assistant reply completed.")).toBeVisible();

  const activeResponse = await request.get(
    `/v1/sessions/${session.id}/tool-approvals`,
    { headers: { Authorization: "Bearer e2e-secret" } },
  );
  expect((await activeResponse.json()).items).toHaveLength(1);
  await page.reload();
  const active = page.getByRole("region", { name: "Active tool approvals" });
  await expect(active).toContainText("echo");
  await composer.fill("//approval echo-a");
  await composer.press("Enter");
  await page.getByText("echo-a: echo", { exact: true }).last().click();
  await expect(page.getByText(/Authorized by reusable approval/)).toBeVisible();

  await active.getByRole("button", { name: "Revoke" }).click();
  await expect(active).toHaveCount(0);
});
