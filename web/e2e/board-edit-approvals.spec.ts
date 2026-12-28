import {
  type APIRequestContext,
  expect,
  type Page,
  test,
} from "@playwright/test";

import { AUTH, resetSessions, seedAgent } from "./helpers";

interface Project {
  id: string;
  name: string;
}

interface Session {
  id: string;
}

interface BoardCard {
  id: string;
  title: string;
  description: string | null;
}

async function postJson<T>(
  request: APIRequestContext,
  path: string,
  data: object,
): Promise<T> {
  const response = await request.post(path, { headers: AUTH, data });
  expect(response.ok(), await response.text()).toBeTruthy();
  return (await response.json()) as T;
}

async function setupBoard(request: APIRequestContext, label: string) {
  const info = (await (
    await request.get("/v1/info", { headers: AUTH })
  ).json()) as {
    active_workspace_id: string;
    capabilities: string[];
  };
  expect(info.capabilities).toContain("project-board-edit-approval");
  const collection = `/v1/workspaces/${info.active_workspace_id}/projects`;
  const suffix = `${Date.now()}-${Math.random().toString(36).slice(2, 7)}`;
  const project = await postJson<Project>(request, collection, {
    name: `${label} ${suffix}`,
  });
  const projectPath = `${collection}/${project.id}`;
  const enabled = await request.patch(projectPath, {
    headers: { ...AUTH, "Content-Type": "application/merge-patch+json" },
    data: { board_enabled: true },
  });
  expect(enabled.ok(), await enabled.text()).toBeTruthy();
  const agent = await seedAgent(request, `${label} writer ${suffix}`);
  return { project, projectPath, boardPath: `${projectPath}/board`, agent };
}

async function createCard(
  request: APIRequestContext,
  boardPath: string,
  title: string,
  description: string,
): Promise<BoardCard> {
  return postJson<BoardCard>(request, `${boardPath}/cards`, {
    creation_id: crypto.randomUUID(),
    title,
    description,
    task_type: "task",
  });
}

async function createSession(
  request: APIRequestContext,
  projectId: string,
  agentId: string,
): Promise<Session> {
  return postJson<Session>(request, "/v1/sessions", {
    project_id: projectId,
    agent_id: agentId,
  });
}

async function openSession(page: Page, sessionId: string) {
  await page.goto("/#token=e2e-secret");
  await page.waitForURL((url) => !url.hash.startsWith("#token="));
  await page.goto(`/#/sessions/${sessionId}`);
  await expect(
    page.getByRole("textbox", { name: "Message", exact: true }),
  ).toBeEnabled();
}

async function proposeBoardEdit(page: Page, proposal: Record<string, unknown>) {
  const composer = page.getByRole("textbox", { name: "Message", exact: true });
  await composer.fill(`//board-edit ${JSON.stringify(proposal)}`);
  await composer.press("Enter");
  const review = page.getByRole("form", { name: "Board edit review" });
  await expect(review).toBeVisible();
  return review;
}

async function readCard(
  request: APIRequestContext,
  boardPath: string,
  cardId: string,
): Promise<BoardCard> {
  const response = await request.get(`${boardPath}/cards/${cardId}`, {
    headers: AUTH,
  });
  expect(response.ok(), await response.text()).toBeTruthy();
  return (await response.json()) as BoardCard;
}

async function readReviews(request: APIRequestContext, sessionId: string) {
  const response = await request.get(
    `/v1/sessions/${sessionId}/board-edit-reviews`,
    { headers: AUTH },
  );
  expect(response.ok(), await response.text()).toBeTruthy();
  return (await response.json()) as {
    items: { request_id: string; outcome: string }[];
  };
}

test.beforeEach(async ({ request }) => {
  await resetSessions(request);
});

test("approves an inline edit, preserves a long literal diff, and restores history", async ({
  page,
  request,
}) => {
  const { project, boardPath, agent } = await setupBoard(
    request,
    "Board edit approval",
  );
  const card = await createCard(
    request,
    boardPath,
    "Draft release notes",
    "Old line\nKeep this line",
  );
  const session = await createSession(request, project.id, agent.id);
  const longLine = `Release checklist ${"with a deliberately long line that must wrap without widening the chat ".repeat(3)}${"https://example.test/".concat("segment-".repeat(12))}end`;
  const nextDescription = ["First new line", longLine, "Second new line"].join(
    "\n",
  );
  await openSession(page, session.id);

  const review = await proposeBoardEdit(page, {
    card_id: card.id,
    reason: "Update after review.",
    description: nextDescription,
  });
  await expect(review).toContainText(`Board edit requested by ${agent.name}`);
  await expect(review).toContainText(project.name);
  await expect(review).toContainText("Draft release notes");
  await expect(review).toContainText("Update after review.");
  await expect(review).toContainText("+First new line");
  await expect(review).toContainText("+Second new line");
  await expect(review).toContainText("-Old line");

  const apply = review.getByRole("button", { name: "Apply changes" });
  const reject = review.getByRole("button", { name: "Reject" });
  await expect(apply).toHaveClass(/btn-primary/);
  expect(await reject.getAttribute("class")).not.toContain("btn-primary");
  await expect(review.getByRole("button", { name: /Allow/ })).toHaveCount(0);
  const applyBox = await apply.boundingBox();
  const rejectBox = await reject.boundingBox();
  if (!applyBox || !rejectBox) {
    throw new Error("Missing board edit action geometry");
  }
  expect(applyBox.x + applyBox.width).toBeLessThanOrEqual(rejectBox.x);

  const fits = async (width: number) => {
    await expect
      .poll(() =>
        page.evaluate(
          () => document.documentElement.scrollWidth <= window.innerWidth,
        ),
      )
      .toBe(true);
    expect(await page.evaluate(() => window.innerWidth)).toBe(width);
    const diff = review.locator(".board-edit-diff");
    await expect(diff).toBeVisible();
    const box = await diff.boundingBox();
    const reviewBox = await review.boundingBox();
    if (!box || !reviewBox) {
      throw new Error("Missing board edit diff geometry");
    }
    expect(box.x).toBeGreaterThanOrEqual(reviewBox.x - 1);
    expect(box.x + box.width).toBeLessThanOrEqual(
      reviewBox.x + reviewBox.width + 1,
    );
    expect(
      await diff.evaluate(
        (element) => element.scrollWidth <= element.clientWidth + 1,
      ),
    ).toBe(true);
  };

  await fits(1280);
  await page.setViewportSize({ width: 390, height: 844 });
  await fits(390);
  const narrowApplyBox = await apply.boundingBox();
  const narrowRejectBox = await reject.boundingBox();
  if (!narrowApplyBox || !narrowRejectBox) {
    throw new Error("Missing narrow board edit action geometry");
  }
  expect(narrowApplyBox.x + narrowApplyBox.width).toBeLessThanOrEqual(
    narrowRejectBox.x,
  );

  await page.setViewportSize({ width: 1280, height: 800 });
  await apply.click();

  const history = page.getByRole("region", { name: "Board edit review" });
  await expect(history).toContainText("Applied");
  await expect(history).toContainText("+Second new line");
  await expect(history.getByRole("button")).toHaveCount(0);
  await expect(
    page.getByRole("form", { name: "Board edit review" }),
  ).toHaveCount(0);

  await page.reload();
  await expect(history).toContainText("Applied");
  await expect(history).toContainText("+First new line");
  await expect(history.getByRole("button")).toHaveCount(0);
  await page.setViewportSize({ width: 390, height: 844 });
  await expect(history.locator(".board-edit-diff")).toBeVisible();
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= window.innerWidth,
    ),
  ).toBe(true);

  const saved = await readCard(request, boardPath, card.id);
  expect(saved.title).toBe("Draft release notes");
  expect(saved.description).toBe(nextDescription);
  const reviews = await readReviews(request, session.id);
  expect(reviews.items).toHaveLength(1);
  expect(reviews.items[0].outcome).toBe("applied");
});

test("denies a board edit and keeps the read-only denial after reload", async ({
  page,
  request,
}) => {
  const { project, boardPath, agent } = await setupBoard(
    request,
    "Board edit denial",
  );
  const card = await createCard(
    request,
    boardPath,
    "Original title",
    "Original description",
  );
  const session = await createSession(request, project.id, agent.id);
  await openSession(page, session.id);

  const review = await proposeBoardEdit(page, {
    card_id: card.id,
    reason: "Change the title.",
    title: "Denied title",
  });
  await expect(review).toContainText("-Original title");
  await expect(review).toContainText("+Denied title");
  await review.getByRole("button", { name: "Reject" }).click();

  const history = page.getByRole("region", { name: "Board edit review" });
  await expect(history).toContainText("Rejected");
  await expect(history).toContainText("+Denied title");
  await expect(history.getByRole("button")).toHaveCount(0);
  await expect(
    page.getByRole("form", { name: "Board edit review" }),
  ).toHaveCount(0);
  await page.reload();
  await expect(history).toContainText("Rejected");
  await expect(history.getByRole("button")).toHaveCount(0);

  const saved = await readCard(request, boardPath, card.id);
  expect(saved.title).toBe(card.title);
  expect(saved.description).toBe(card.description);
  const reviews = await readReviews(request, session.id);
  expect(reviews.items).toHaveLength(1);
  expect(reviews.items[0].outcome).toBe("denied");
});

test("marks a pending edit stale when a second session applies another change", async ({
  page,
  request,
}) => {
  const { project, boardPath, agent } = await setupBoard(
    request,
    "Board edit stale",
  );
  const secondAgent = await seedAgent(
    request,
    `Board edit second writer ${Date.now()}`,
  );
  const card = await createCard(
    request,
    boardPath,
    "Original title",
    "Original description",
  );
  const firstSession = await createSession(request, project.id, agent.id);
  const secondSession = await createSession(
    request,
    project.id,
    secondAgent.id,
  );
  await openSession(page, firstSession.id);
  await proposeBoardEdit(page, {
    card_id: card.id,
    reason: "First change.",
    title: "First proposal",
  });

  const turn = await postJson<{ id: string }>(
    request,
    `/v1/sessions/${secondSession.id}/turns`,
    {
      text: `/board-edit ${JSON.stringify({
        card_id: card.id,
        reason: "Second change.",
        description: "Second session description",
      })}`,
    },
  );
  expect(turn.id).toBeTruthy();
  let pendingEdit: {
    id: string;
    preview?: { preview_id?: string };
  } | null = null;
  await expect
    .poll(async () => {
      const response = await request.get(
        `/v1/sessions/${secondSession.id}/tool-approval-requests`,
        { headers: AUTH },
      );
      if (!response.ok()) return null;
      const body = (await response.json()) as {
        items: {
          id: string;
          preview?: { preview_id: string };
        }[];
      };
      pendingEdit = body.items[0] ?? null;
      return pendingEdit?.preview?.preview_id ?? null;
    })
    .not.toBeNull();
  if (!pendingEdit?.preview?.preview_id) {
    throw new Error("Missing pending board edit preview");
  }
  const approved = await request.post(
    `/v1/sessions/${secondSession.id}/tool-approvals/${pendingEdit.id}/answer`,
    {
      headers: AUTH,
      data: {
        decision: "allow_once",
        preview_id: pendingEdit.preview.preview_id,
      },
    },
  );
  expect(approved.ok(), await approved.text()).toBeTruthy();

  const stale = page.getByRole("region", { name: "Board edit review" });
  await expect(stale).toContainText("Card changed — stale", {
    timeout: 15_000,
  });
  await expect(stale).toContainText(
    "The card changed before this proposal could be applied.",
  );
  await expect(stale).toContainText("+First proposal");
  await expect(stale.getByRole("button")).toHaveCount(0);
  await expect(
    page.getByRole("form", { name: "Board edit review" }),
  ).toHaveCount(0);

  await page.reload();
  await expect(
    page.getByRole("region", { name: "Board edit review" }),
  ).toContainText("Card changed — stale");
  await expect(page.getByRole("button", { name: "Apply changes" })).toHaveCount(
    0,
  );

  const saved = await readCard(request, boardPath, card.id);
  expect(saved.title).toBe("Original title");
  expect(saved.description).toBe("Second session description");
  const firstReviews = await readReviews(request, firstSession.id);
  expect(firstReviews.items).toHaveLength(1);
  expect(firstReviews.items[0].outcome).toBe("stale");
  const secondReviews = await readReviews(request, secondSession.id);
  expect(secondReviews.items).toHaveLength(1);
  expect(secondReviews.items[0].outcome).toBe("applied");
});
