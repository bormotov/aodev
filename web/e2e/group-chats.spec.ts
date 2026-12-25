import { expect, test } from "@playwright/test";

import { AUTH, resetSessions, seedAgent } from "./helpers";

test.beforeEach(async ({ request }) => {
  await resetSessions(request);
});

test("restores a stopped group answer and queued cancellation after reload", async ({
  page,
  request,
}) => {
  test.setTimeout(30_000);
  const first = await seedAgent(request, "Group Reviewer");
  const second = await seedAgent(request, "Group Editor");
  const info = await request.get("/v1/info", { headers: AUTH });
  expect((await info.json()).capabilities).toContain("multi-agent-chats");
  const created = await request.post("/v1/sessions", {
    headers: AUTH,
    data: {
      title: "Comparison chat",
      agent_participants: [
        { agent_id: first.id, display_name: "Reviewer" },
        { agent_id: second.id, display_name: "Editor" },
      ],
    },
  });
  expect(created.ok()).toBeTruthy();
  const createdSession = (await created.json()) as {
    session_participants: { kind: string }[];
    id: string;
  };
  expect(
    createdSession.session_participants.filter((item) => item.kind === "agent"),
  ).toHaveLength(2);
  const detail = await request.get(`/v1/sessions/${createdSession.id}`, {
    headers: AUTH,
  });
  expect(
    (await detail.json()).session_participants.filter(
      (item: { kind: string }) => item.kind === "agent",
    ),
  ).toHaveLength(2);

  await page.goto("/#token=e2e-secret");
  await page.getByRole("link", { name: /Comparison chat/ }).click();
  await expect(page.getByRole("group", { name: "Responders" })).toBeVisible();
  const composer = page.getByLabel("Message", { exact: true });
  await composer.fill("//slow-after-text");
  await page.keyboard.press("Enter");

  await expect(page.getByText("Partial answer before waiting.")).toBeVisible();
  const stopAll = page.getByRole("button", { name: "Stop all" });
  await expect(stopAll).toBeEnabled();
  await stopAll.click();
  await expect(
    page.getByText("Cancelled before starting: Editor"),
  ).toBeVisible();

  await page.reload();
  await expect(page.getByText("Partial answer before waiting.")).toHaveCount(1);
  await expect(page.getByText("Turn cancelled.")).toBeVisible();
  await expect(
    page.getByText("Cancelled before starting: Editor"),
  ).toBeVisible();
  await expect(composer).toBeEnabled();
});

test("restores a group approval wait after reload", async ({
  page,
  request,
}) => {
  test.setTimeout(30_000);
  const first = await seedAgent(request, "Approval Reviewer");
  const second = await seedAgent(request, "Approval Editor");
  const created = await request.post("/v1/sessions", {
    headers: AUTH,
    data: {
      title: "Approval comparison",
      agent_participants: [
        { agent_id: first.id, display_name: "Reviewer" },
        { agent_id: second.id, display_name: "Editor" },
      ],
    },
  });
  expect(created.ok()).toBeTruthy();

  await page.goto("/#token=e2e-secret");
  await page.getByRole("link", { name: /Approval comparison/ }).click();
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
});

test("reconciles a fast group handoff from history after reload", async ({
  page,
  request,
}) => {
  const first = await seedAgent(request, "Fast Reviewer");
  const second = await seedAgent(request, "Fast Editor");
  const created = await request.post("/v1/sessions", {
    headers: AUTH,
    data: {
      title: "Fast comparison",
      agent_participants: [
        { agent_id: first.id, display_name: "Reviewer" },
        { agent_id: second.id, display_name: "Editor" },
      ],
    },
  });
  expect(created.ok()).toBeTruthy();

  await page.goto("/#token=e2e-secret");
  await page.getByRole("link", { name: /Fast comparison/ }).click();
  const composer = page.getByLabel("Message", { exact: true });
  await composer.fill("compare quickly");
  await composer.press("Enter");

  const replies = page.getByText("compare quickly", { exact: true });
  await expect(replies).toHaveCount(3);
  await page.reload();
  await expect(replies).toHaveCount(3);
  const transcript = page.getByRole("region", { name: "Chat transcript" });
  await expect(transcript.getByText("Reviewer", { exact: true })).toBeVisible();
  await expect(transcript.getByText("Editor", { exact: true })).toBeVisible();
});

test("shows a failed participant and continues the group queue", async ({
  page,
  request,
}) => {
  const first = await seedAgent(request, "Failure Reviewer");
  const second = await seedAgent(request, "Failure Editor");
  const created = await request.post("/v1/sessions", {
    headers: AUTH,
    data: {
      title: "Failure comparison",
      agent_participants: [
        { agent_id: first.id, display_name: "Reviewer" },
        { agent_id: second.id, display_name: "Editor" },
      ],
    },
  });
  expect(created.ok()).toBeTruthy();

  await page.goto("/#token=e2e-secret");
  await page.getByRole("link", { name: /Failure comparison/ }).click();
  const composer = page.getByLabel("Message", { exact: true });
  await composer.fill("//fail");
  await composer.press("Enter");

  const failures = page.getByRole("alert").filter({
    hasText: "The inference backend could not complete the request.",
  });
  await expect(failures).toHaveCount(2);
  await page.reload();
  await expect(failures).toHaveCount(2);
});
