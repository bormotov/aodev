import { expect, test } from "@playwright/test";

import { AUTH, resetSessions, seedAgent } from "./helpers";

test.beforeEach(async ({ request }) => {
  await resetSessions(request);
});

test("completes and highlights group mentions and marks a reply for the user", async ({
  page,
  request,
}) => {
  const first = await seedAgent(request, "Mention Reviewer");
  const second = await seedAgent(request, "Mention Editor");
  const created = await request.post("/v1/sessions", {
    headers: AUTH,
    data: {
      title: "Mention chat",
      agent_participants: [
        { agent_id: first.id, display_name: "Reviewer" },
        { agent_id: second.id, display_name: "Editor" },
      ],
    },
  });
  expect(created.ok()).toBeTruthy();
  const session = (await created.json()) as {
    id: string;
    mentions_enabled: boolean;
    session_participants: {
      id: string;
      kind: string;
      display_name?: string | null;
    }[];
  };
  expect(session.mentions_enabled).toBe(true);
  const members = session.session_participants.filter(
    (participant) => participant.kind === "agent",
  );
  const info = await request.get("/v1/info", { headers: AUTH });
  expect((await info.json()).capabilities).toContain("group-chat-mentions");

  await page.goto("/#token=e2e-secret");
  await page.getByRole("link", { name: /Mention chat/ }).click();
  await expect(page.getByText("Reviewer", { exact: true })).toBeVisible();
  await page.setViewportSize({ width: 390, height: 844 });
  const composer = page.getByLabel("Message", { exact: true });
  const submitted = page.waitForRequest((item) =>
    item.url().includes(`/sessions/${session.id}/turns`),
  );
  await composer.fill("Please @Editor check this, typo @Edtor and @user");
  await page.getByRole("button", { name: "Send", exact: true }).click();
  expect((await submitted).postDataJSON().group_mentions).toBe(true);

  const transcript = page.getByRole("region", { name: "Chat transcript" });
  await expect(transcript.locator(".chat-mention")).toHaveCount(4);
  await expect(
    transcript.getByRole("img", { name: "Mentioned you" }),
  ).toHaveCount(1);
  await expect(transcript).toContainText("typo @Edtor");
  await page.reload();
  await expect(transcript.locator(".chat-mention")).toHaveCount(4);
  await expect(
    transcript.getByRole("img", { name: "Mentioned you" }),
  ).toHaveCount(1);

  await page.setViewportSize({ width: 1280, height: 900 });
  await composer.fill("Follow up without a mention");
  await page.getByRole("button", { name: "Send", exact: true }).click();
  await expect(transcript).toContainText("Follow up without a mention");
  const history = await request.get(`/v1/sessions/${session.id}/messages`, {
    headers: AUTH,
  });
  const userMessages = (
    (await history.json()) as {
      items: {
        role: string;
        addressed_participant_ids?: string[];
        mentions_applied?: boolean;
      }[];
    }
  ).items.filter((message) => message.role === "user");
  expect(userMessages).toHaveLength(2);
  expect(userMessages[0].mentions_applied).toBe(true);
  expect(userMessages[0].addressed_participant_ids).toEqual([members[1].id]);
  expect(userMessages[1].mentions_applied).toBe(true);
  expect(userMessages[1].addressed_participant_ids).toEqual(
    members.map((participant) => participant.id),
  );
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
  await page.getByRole("button", { name: "More actions", exact: true }).click();
  await page.getByRole("menuitem", { name: "Responders" }).click();
  await expect(page.getByRole("group", { name: "Responders" })).toBeVisible();
  await page.getByRole("button", { name: "Close" }).click();
  const composer = page.getByLabel("Message", { exact: true });
  await composer.fill("//slow-after-text");
  await page.keyboard.press("Enter");

  await expect(page.getByText("Partial answer before waiting.")).toBeVisible();
  const stopAll = page.getByRole("button", { name: "Stop all" });
  await expect(stopAll).toBeEnabled();
  await expect(stopAll).toHaveAttribute("title", "Stop all");
  await expect(stopAll).toHaveText("");
  await expect(stopAll.locator("svg")).toBeVisible();
  await stopAll.click();
  await page.getByRole("button", { name: "More actions", exact: true }).click();
  await page.getByRole("menuitem", { name: "Responders" }).click();
  await expect(
    page.getByText("Cancelled before starting: Editor"),
  ).toBeVisible();

  await page.reload();
  await expect(page.getByText("Partial answer before waiting.")).toHaveCount(1);
  await expect(page.getByText("Turn cancelled.")).toBeVisible();
  await page.getByRole("button", { name: "More actions", exact: true }).click();
  await page.getByRole("menuitem", { name: "Responders" }).click();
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
