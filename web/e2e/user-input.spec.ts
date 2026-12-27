import { expect, test } from "@playwright/test";

import { AUTH, resetSessions, seedSession } from "./helpers";

test.beforeEach(async ({ request }) => {
  await resetSessions(request);
});

test("answers and dismisses structured questions from the session list", async ({
  page,
  request,
}) => {
  await seedSession(request);
  await page.route("**/v1/info", async (route) => {
    const response = await route.fetch();
    const info = await response.json();
    await route.fulfill({
      response,
      json: {
        ...info,
        capabilities: info.capabilities.filter(
          (capability: string) => capability !== "session-branching",
        ),
      },
    });
  });
  await page.goto("/#token=e2e-secret");
  await expect(page.getByRole("button", { name: "Sign out" })).toBeVisible();

  // Open the session from the list and ask the structured question.
  await page.getByRole("link", { name: /Untitled/ }).click();
  const composer = page.getByLabel("Message", { exact: true });
  await composer.fill("//ask-user");
  await page.keyboard.press("Enter");

  // One inline card identifies the questions and their options.
  const form = page.getByRole("form", { name: /Questions from/ });
  await expect(form).toHaveCount(1);
  await expect(
    form.getByRole("button", { name: "Submit answers in new branch" }),
  ).toHaveCount(0);
  await expect(form).toContainText("Which environment should I deploy to?");
  await expect(form).toContainText(
    "Which checks should run before the deploy?",
  );
  await expect(form).toContainText("Pre-production environment");

  // The session reports its wait in the chat and in the session list, and the
  // active turn keeps the composer disabled with Stop available.
  await expect(page.getByText("Waiting for your answer…")).toBeVisible();
  await expect(
    page.getByRole("link", { name: /waiting for answer/ }),
  ).toBeVisible();
  await expect(composer).toBeDisabled();
  await expect(page.getByRole("button", { name: "Stop" })).toBeVisible();

  // Reload: pending discovery restores exactly one actionable card.
  await page.reload();
  await expect(form).toHaveCount(1);
  await expect(page.getByText("Waiting for your answer…")).toBeVisible();
  await expect(composer).toBeDisabled();

  // Mixed submission: an option answer for one question, free text for the other.
  await page.getByRole("radio", { name: /Staging/ }).check();
  await page
    .getByRole("checkbox", { name: "Answer with your own text" })
    .nth(1)
    .check();
  await page.getByLabel("Your answer").nth(1).fill("Unit tests only");
  await page.getByLabel("Your answer").nth(1).press("Enter");

  // The original turn resumes and finishes without another chat message.
  await expect(form).toHaveCount(0);
  await expect(page.getByText("Waiting for your answer…")).toHaveCount(0);
  await expect(page.getByText("Assistant reply completed.")).toBeVisible();
  await expect(page.getByLabel("Message", { exact: true })).toBeEnabled();

  // The transcript keeps the accepted answers as read-only history.
  await expect(page.getByText("Answered", { exact: true })).toHaveCount(1);
  await expect(page.getByText("Staging", { exact: true })).toHaveCount(1);
  await expect(page.getByText("Unit tests only")).toHaveCount(1);

  // Reopening the session later still shows the read-only card.
  await page.reload();
  await expect(page.getByText("Answered", { exact: true })).toHaveCount(1);
  await expect(page.getByText("Staging", { exact: true })).toHaveCount(1);
  await expect(page.getByRole("form", { name: /Questions from/ })).toHaveCount(
    0,
  );

  // Dismissal case: the request resolves declined and stays in history.
  await page.getByLabel("Message", { exact: true }).fill("//ask-user");
  await page.keyboard.press("Enter");
  await expect(form).toHaveCount(1);
  await page.getByRole("button", { name: "Dismiss" }).click();
  await expect(form).toHaveCount(0);
  await expect(page.getByText("Assistant reply completed.")).toHaveCount(1);
  await expect(page.getByText("Dismissed", { exact: true })).toHaveCount(1);

  // The dismissed outcome survives a reload as read-only history.
  await page.reload();
  await expect(page.getByText("Dismissed", { exact: true })).toHaveCount(1);
  await expect(page.getByText("Answered", { exact: true })).toHaveCount(1);
});

test("branches an answer and keeps the source independently answerable", async ({
  page,
  request,
}) => {
  const source = await seedSession(request);
  await page.goto("/#token=e2e-secret");
  await page.getByRole("link", { name: /Untitled/ }).click();
  const sourceUrl = page.url();
  const composer = page.getByRole("textbox", { name: "Message", exact: true });
  await composer.fill("//ask-user-batch");
  await composer.press("Enter");
  const form = page.getByRole("form", { name: /Questions from/ });
  await expect(form).toBeVisible();
  const branch = form.getByRole("button", {
    name: "Submit answers in new branch",
  });
  const submit = form.getByRole("button", {
    name: "Submit answers",
    exact: true,
  });
  const dismiss = form.getByRole("button", { name: "Dismiss" });
  await expect(branch).toHaveAttribute("title", "Submit answers in new branch");
  await expect(submit).toHaveAttribute("title", "Submit answers");
  await branch.press("Enter");
  await expect(form.getByRole("alert")).toContainText("Answer every question");
  await form.getByRole("radio", { name: /Production/ }).check();
  await form.getByRole("checkbox", { name: "Unit tests" }).check();

  const operations: string[] = [];
  let releaseFirst = () => {};
  const firstAttempt = new Promise<void>((resolve) => {
    releaseFirst = resolve;
  });
  await page.route(`**/v1/sessions/${source.id}/branches`, async (route) => {
    operations.push(route.request().postDataJSON().operation_id);
    if (operations.length === 1) {
      await firstAttempt;
      await route.abort();
    } else await route.continue();
  });
  await branch.press("Space");
  await expect(submit).toBeDisabled();
  await expect(branch).toBeDisabled();
  await expect(dismiss).toBeDisabled();
  releaseFirst();
  await expect(form.getByRole("alert")).toBeVisible();
  await expect(form.getByRole("radio", { name: /Production/ })).toBeChecked();
  await expect(
    form.getByRole("checkbox", { name: "Unit tests" }),
  ).toBeChecked();
  await branch.press("Enter");
  await expect(page).not.toHaveURL(sourceUrl);
  await expect(page.getByText("Answered", { exact: true })).toBeVisible();
  await expect(page.getByText("Production", { exact: true })).toBeVisible();
  expect(operations).toHaveLength(2);
  expect(operations[0]).toBe(operations[1]);

  await page.goto(sourceUrl);
  await expect(form).toBeVisible();
  await expect(branch).toBeEnabled();
  await form.getByRole("radio", { name: /Staging/ }).check();
  await form.getByRole("checkbox", { name: "Integration tests" }).check();
  await submit.click();
  await expect(page).toHaveURL(sourceUrl);
  await expect(page.getByText("Staging", { exact: true })).toBeVisible();
  await expect(composer).toBeEnabled();
});

test("branches a composer reply and confirms only the previewed subtree", async ({
  page,
  request,
}) => {
  const source = await seedSession(request);
  const path = `/v1/sessions/${source.id}`;
  await page.goto("/#token=e2e-secret");
  await page.locator(`a[href="#/sessions/${source.id}"]`).click();
  const sourceUrl = page.url();
  const composer = page.getByRole("textbox", { name: "Message", exact: true });
  const send = page.getByRole("button", { name: "Send", exact: true });
  const branch = page.getByRole("button", {
    name: "Send in new branch",
    exact: true,
  });
  await expect(send).toBeDisabled();
  await expect(branch).toBeDisabled();
  const sendBox = await send.boundingBox();
  const branchBox = await branch.boundingBox();
  const composerBox = await composer.boundingBox();
  expect(sendBox).not.toBeNull();
  expect(branchBox).not.toBeNull();
  expect(composerBox).not.toBeNull();
  if (sendBox && branchBox && composerBox) {
    expect(sendBox.x).toBeGreaterThan(composerBox.x + composerBox.width);
    expect(branchBox.x).toBeGreaterThan(sendBox.x + sendBox.width);
    expect(branchBox.x - sendBox.x - sendBox.width).toBeLessThan(12);
    expect(branchBox.width).toBeCloseTo(sendBox.width);
    expect(branchBox.height).toBeCloseTo(sendBox.height);
    expect(branchBox.y).toBeCloseTo(sendBox.y);
  }
  await composer.fill("Shared context");
  await composer.press("Enter");
  await expect(page.getByText("Assistant reply completed.")).toBeVisible();
  await expect(page).toHaveURL(sourceUrl);

  await expect(composer).toBeEnabled();
  await composer.fill("Only in this branch");
  await composer.press("Tab");
  await expect(send).toBeFocused();
  await send.press("Tab");
  await expect(branch).toBeFocused();
  await branch.click();
  await expect(page).not.toHaveURL(sourceUrl);
  await expect(
    page.getByText("Only in this branch", { exact: true }).first(),
  ).toBeVisible();
  await expect(composer).toBeEnabled();

  await page.goto(sourceUrl);
  async function preview(total: number) {
    await page
      .getByRole("button", { name: "More actions", exact: true })
      .click();
    await page.getByRole("menuitem", { name: "Delete" }).click();
    const dialog = page.getByRole("dialog", { name: "Delete this session?" });
    await expect(dialog).toContainText(`(${total} sessions)`);
    return dialog;
  }
  const declined = await preview(2);
  await declined.getByRole("button", { name: "Cancel" }).click();
  await expect(declined).not.toBeVisible();
  expect((await request.get(path, { headers: AUTH })).status()).toBe(200);

  const stale = await preview(2);
  const detail = await request.get(path, { headers: AUTH });
  const newBranch = await request.post(`${path}/branches`, {
    headers: AUTH,
    data: {
      kind: "text",
      operation_id: "later-branch",
      expected_boundary: (await detail.json()).branch_boundary,
      text: "Another branch",
    },
  });
  expect(newBranch.status()).toBe(202);
  const { session, turn } = await newBranch.json();
  await expect
    .poll(async () => {
      const result = await request.get(
        `/v1/sessions/${session.id}/turns/${turn.id}`,
        {
          headers: AUTH,
        },
      );
      return (await result.json()).status;
    })
    .toBe("finished");
  await stale.getByRole("button", { name: "Delete" }).click();
  await expect(page.getByText("Session subtree changed")).toBeVisible();
  expect((await request.get(path, { headers: AUTH })).status()).toBe(200);

  const refreshed = await preview(3);
  await refreshed.getByRole("button", { name: "Delete" }).click();
  await expect
    .poll(async () => (await request.get(path, { headers: AUTH })).status())
    .toBe(404);

  const leaf = await seedSession(request);
  await page.goto(`/#/sessions/${leaf.id}`);
  await page.getByRole("button", { name: "More actions", exact: true }).click();
  await page.getByRole("menuitem", { name: "Delete" }).click();
  const leafDialog = page.getByRole("dialog", { name: "Delete this session?" });
  await expect(leafDialog).toContainText("This will remove the conversation.");
  await leafDialog.getByRole("button", { name: "Delete" }).click();
  await expect
    .poll(async () =>
      (
        await request.get(`/v1/sessions/${leaf.id}`, { headers: AUTH })
      ).status(),
    )
    .toBe(404);
});
