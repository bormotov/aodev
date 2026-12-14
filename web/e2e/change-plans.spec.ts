import {
  type APIRequestContext,
  expect,
  type Page,
  test,
} from "@playwright/test";

import { AUTH, resetSessions } from "./helpers";

// The server composes an authorized deterministic proposer for this suite: the
// global `plan-proposer` Agent, its host-managed creation grant and the
// `plan-fixture` backend that submits the plan carried by the prompt.
const PROPOSER_ID = "plan-proposer";

interface PlanSummary {
  id: string;
  status: string;
}

function proposal(items: Record<string, unknown>[]): string {
  return `//change-plan-fixture ${JSON.stringify({ items })}`;
}

async function seedProposerSession(
  request: APIRequestContext,
): Promise<string> {
  const res = await request.post("/v1/sessions", {
    headers: AUTH,
    data: { agent_id: PROPOSER_ID },
  });
  expect(res.ok()).toBeTruthy();
  return ((await res.json()) as { id: string }).id;
}

/** Register a managed Skill so a proposed item of the same name collides. */
async function seedManagedSkill(
  request: APIRequestContext,
  name: string,
): Promise<void> {
  const res = await request.post("/v1/skills", {
    headers: AUTH,
    data: {
      name,
      description: "Existing guide.",
      body: "Follow the existing guide.",
    },
  });
  expect(res.ok()).toBeTruthy();
}

async function sessionPlans(
  request: APIRequestContext,
  sessionId: string,
): Promise<PlanSummary[]> {
  const res = await request.get(`/v1/sessions/${sessionId}/change-plans`, {
    headers: AUTH,
    params: { status: "all" },
  });
  expect(res.ok()).toBeTruthy();
  return ((await res.json()) as { items: PlanSummary[] }).items;
}

/** The review card whose heading reports one lifecycle status. */
function card(page: Page, status: string) {
  return page.getByRole("region", { name: new RegExp(`· ${status}$`) }).first();
}

function planItem(scope: ReturnType<typeof card>, name: string) {
  return scope.getByRole("listitem").filter({ hasText: name });
}

function sessionRow(page: Page, sessionId: string) {
  return page.locator(
    `li.session-tree-node:has(a[href="#/sessions/${sessionId}"])`,
  );
}

async function submitProposal(
  page: Page,
  items: Record<string, unknown>[],
): Promise<void> {
  const composer = page.getByLabel("Message", { exact: true });
  await composer.fill(proposal(items));
  await composer.press("Enter");
}

function nonce(): string {
  return `${Date.now()}-${Math.random().toString(36).slice(2, 7)}`;
}

test.beforeEach(async ({ request }) => {
  await resetSessions(request);
});

test("reviews a live proposal, decides both plans and reopens the applied plan from audit", async ({
  page,
  request,
}) => {
  const suffix = nonce();
  const freshName = `E2E fresh guide ${suffix}`;
  const takenName = `E2E taken guide ${suffix}`;
  const secondName = `E2E second guide ${suffix}`;
  await seedManagedSkill(request, takenName);
  const sessionId = await seedProposerSession(request);

  await page.setViewportSize({ width: 1280, height: 900 });
  await page.goto("/#token=e2e-secret");
  await expect(page.getByRole("button", { name: "Sign out" })).toBeVisible();
  await page.goto(`/#/sessions/${sessionId}`);

  await submitProposal(page, [
    {
      key: "fresh",
      kind: "skill",
      name: freshName,
      body: "Use the new guide.",
    },
    {
      key: "taken",
      kind: "skill",
      name: takenName,
      body: "Collides with an existing Skill.",
    },
  ]);

  // The live card shows the agent-attributed proposal and the advisory preview.
  const pending = card(page, "Awaiting review");
  await expect(pending).toBeVisible();
  await expect(
    pending.getByRole("heading", {
      name: "Proposed by Plan proposer · Awaiting review",
    }),
  ).toBeVisible();
  await expect(
    pending.getByText(
      "This preview reflects the current state. Apply checks again for conflicts.",
    ),
  ).toBeVisible();
  await expect(
    planItem(pending, freshName).getByText("No conflict detected"),
  ).toBeVisible();
  await expect(
    planItem(pending, takenName).getByText("Expected to skip"),
  ).toBeVisible();
  await expect(
    planItem(pending, takenName).getByText(
      "A managed Skill with this name already exists.",
    ),
  ).toBeVisible();
  await expect(
    pending.getByRole("button", { name: "Apply", exact: true }),
  ).toBeVisible();
  await expect(
    pending.getByRole("button", { name: "Decline", exact: true }),
  ).toBeVisible();

  // Chat and the session row both indicate the plan awaiting review.
  await expect(
    page.getByRole("button", { name: "Plan awaiting review" }),
  ).toBeVisible();
  await expect(
    sessionRow(page, sessionId).getByRole("link"),
  ).toHaveAccessibleName(/Plan awaiting review/);

  // Reloading before any decision restores the card from durable records.
  await page.reload();
  await expect(page.getByRole("button", { name: "Sign out" })).toBeVisible();
  await expect(card(page, "Awaiting review")).toBeVisible();
  await expect(
    card(page, "Awaiting review").getByRole("button", {
      name: "Apply",
      exact: true,
    }),
  ).toBeVisible();

  // Applying records partial outcomes: one item created, one in conflict.
  await card(page, "Awaiting review")
    .getByRole("button", { name: "Apply", exact: true })
    .focus();
  await page.keyboard.press("Enter");

  const applied = card(page, "Applied");
  await expect(applied).toBeVisible();
  await expect(
    applied.getByText("Applied with some items skipped or failed."),
  ).toBeVisible();
  await expect(
    planItem(applied, freshName).getByText("Created", { exact: true }),
  ).toBeVisible();
  await expect(
    planItem(applied, freshName).getByText("Created resource ID"),
  ).toBeVisible();
  await expect(
    planItem(applied, takenName).getByText("Skipped: conflict"),
  ).toBeVisible();
  await expect(
    planItem(applied, takenName).getByText(
      "A managed Skill with this name already exists.",
    ),
  ).toBeVisible();
  await expect(
    applied.getByRole("button", { name: "Apply", exact: true }),
  ).toHaveCount(0);
  await expect(
    applied.getByRole("button", { name: "Decline", exact: true }),
  ).toHaveCount(0);

  // Nothing awaits review any more, so both indicators clear.
  await expect(
    page.getByRole("button", { name: "Plan awaiting review" }),
  ).toHaveCount(0);
  await expect(
    sessionRow(page, sessionId).getByRole("link"),
  ).not.toHaveAccessibleName(/Plan awaiting review/);

  // A second proposal arrives, and declining it leaves a durable record.
  await submitProposal(page, [
    { key: "second", kind: "skill", name: secondName, body: "Second guide." },
  ]);
  const secondPending = card(page, "Awaiting review");
  await expect(secondPending).toBeVisible();
  await expect(
    page.getByRole("button", { name: "Plan awaiting review" }),
  ).toBeVisible();
  await secondPending
    .getByRole("button", { name: "Decline", exact: true })
    .focus();
  await page.keyboard.press("Enter");
  await expect(card(page, "Declined")).toBeVisible();
  await expect(
    page.getByRole("button", { name: "Plan awaiting review" }),
  ).toHaveCount(0);

  // Reloading keeps both recorded outcomes, and the declined card offers no
  // decision controls.
  await page.reload();
  await expect(page.getByRole("button", { name: "Sign out" })).toBeVisible();
  await expect(card(page, "Applied")).toBeVisible();
  await expect(
    card(page, "Applied").getByText(
      "Applied with some items skipped or failed.",
    ),
  ).toBeVisible();
  const declined = card(page, "Declined");
  await expect(declined).toBeVisible();
  await expect(
    declined.getByRole("button", { name: "Apply", exact: true }),
  ).toHaveCount(0);
  await expect(
    declined.getByRole("button", { name: "Decline", exact: true }),
  ).toHaveCount(0);
  await expect(
    page.getByRole("button", { name: "Plan awaiting review" }),
  ).toHaveCount(0);

  // The applied plan stays browsable from the audit list.
  const plans = await sessionPlans(request, sessionId);
  const appliedPlan = plans.find((plan) => plan.status === "applied");
  const declinedPlan = plans.find((plan) => plan.status === "declined");
  expect(appliedPlan).toBeTruthy();
  expect(declinedPlan).toBeTruthy();

  await page.getByRole("link", { name: "Planned config changes" }).click();
  await expect(
    page.getByRole("heading", { name: "Applied change plans", exact: true }),
  ).toBeVisible();
  await expect(
    page.getByRole("link", { name: `Plan ${appliedPlan?.id}`, exact: true }),
  ).toBeVisible();
  await expect(
    page.getByRole("link", { name: `Plan ${declinedPlan?.id}`, exact: true }),
  ).toHaveCount(0);

  await page
    .getByRole("link", { name: `Plan ${appliedPlan?.id}`, exact: true })
    .click();
  await expect(page).toHaveURL(
    new RegExp(`#/change-plans/${appliedPlan?.id}$`),
  );
  const audit = card(page, "Applied");
  await expect(audit).toBeVisible();
  await expect(audit.getByText("Approved by")).toBeVisible();
  await expect(audit.getByText("local-human", { exact: true })).toBeVisible();
  await expect(audit.getByText("Approved at")).toBeVisible();
  await expect(
    planItem(audit, freshName).getByText("Created", { exact: true }),
  ).toBeVisible();
  await expect(
    planItem(audit, takenName).getByText("Skipped: conflict"),
  ).toBeVisible();

  // The audit route reloads on its own, without the originating chat.
  await page.reload();
  await expect(
    page.getByRole("heading", { name: "Applied change plan", exact: true }),
  ).toBeVisible();
  await expect(card(page, "Applied")).toBeVisible();
});

test("review cards stay keyboard-operable and usable at desktop and narrow widths", async ({
  page,
  request,
}) => {
  const name = `E2E keyboard guide ${nonce()}`;
  const sessionId = await seedProposerSession(request);

  await page.setViewportSize({ width: 1280, height: 900 });
  await page.goto("/#token=e2e-secret");
  await expect(page.getByRole("button", { name: "Sign out" })).toBeVisible();
  await page.goto(`/#/sessions/${sessionId}`);
  await submitProposal(page, [
    { key: "guide", kind: "skill", name, body: "Read this before acting." },
  ]);
  await expect(card(page, "Awaiting review")).toBeVisible();

  for (const width of [1280, 600]) {
    await page.setViewportSize({ width, height: 900 });
    const pending = card(page, "Awaiting review");
    await expect(pending).toBeVisible();
    expect(
      await page.evaluate(
        () => document.documentElement.scrollWidth > window.innerWidth,
      ),
    ).toBe(false);
    for (const control of ["Apply", "Decline"]) {
      const box = await pending
        .getByRole("button", { name: control, exact: true })
        .boundingBox();
      expect(box).not.toBeNull();
      expect(box?.x ?? -1).toBeGreaterThanOrEqual(0);
      expect((box?.x ?? 0) + (box?.width ?? 0)).toBeLessThanOrEqual(width);
    }
    // The Skill body disclosure opens and closes from the keyboard and stays
    // inert text.
    const summary = pending
      .locator("summary")
      .filter({ hasText: "Skill instructions" });
    const body = pending.getByText("Read this before acting.");
    await summary.focus();
    await page.keyboard.press("Enter");
    await expect(body).toBeVisible();
    await summary.focus();
    await page.keyboard.press("Enter");
    await expect(body).toBeHidden();
  }

  // The header indicator moves focus to the plans section from the keyboard.
  const indicator = page.getByRole("button", { name: "Plan awaiting review" });
  await indicator.focus();
  await page.keyboard.press("Enter");
  await expect(
    page.getByRole("region", { name: "Change plans" }),
  ).toBeFocused();

  // The narrow decision is applied with the keyboard and stays laid out.
  await card(page, "Awaiting review")
    .getByRole("button", { name: "Apply", exact: true })
    .focus();
  await page.keyboard.press("Enter");
  await expect(card(page, "Applied")).toBeVisible();
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth > window.innerWidth,
    ),
  ).toBe(false);

  await page.setViewportSize({ width: 1280, height: 900 });
  await expect(card(page, "Applied")).toBeVisible();
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth > window.innerWidth,
    ),
  ).toBe(false);
});
